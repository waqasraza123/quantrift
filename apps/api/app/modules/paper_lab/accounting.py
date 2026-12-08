from datetime import datetime
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, localcontext

from app.core.errors import AppError
from app.modules.paper_lab.schemas import Account, Costs, Fill, Position, Valuation

MONEY = Decimal("0.00000001")
PRICE = Decimal("0.000000000001")
LIMIT = Decimal("10000000000000000")
WARNINGS = (
    "Virtual historical simulation only; recorded prices are not guaranteed real-world fills.",
    "Next finalized close with adverse adjustment is a simplified OHLCV convention, without intrabar order, liquidity or market-impact modeling.",
    "Historical performance does not establish future performance or soundness of original reasoning.",
)


def amount(value: Decimal, rounding: str = ROUND_HALF_EVEN) -> Decimal:
    with localcontext() as context:
        context.prec = 80
        if not value.is_finite() or abs(value) > LIMIT:
            raise AppError(
                422,
                "paper_numeric_range",
                "Virtual accounting value is outside the supported exact numeric range.",
            )
        return value.quantize(MONEY, rounding=rounding)


def simulate(
    account: Account,
    symbol: str,
    side: str,
    quantity: Decimal,
    reference_price: Decimal,
    costs: Costs,
) -> Fill:
    if (
        side not in {"acquire", "dispose"}
        or not quantity.is_finite()
        or quantity <= 0
        or not reference_price.is_finite()
        or reference_price <= 0
    ):
        raise AppError(
            422,
            "paper_invalid_transaction",
            "A positive exact quantity, eligible price and supported virtual action are required.",
        )
    with localcontext() as context:
        context.prec = 80
        if quantity != quantity.quantize(PRICE):
            raise AppError(
                422, "paper_quantity_precision", "Virtual quantities support twelve decimal places."
            )
        adjustment = costs.adjustment_bps / Decimal(10000)
        price = (
            reference_price * (1 + adjustment if side == "acquire" else 1 - adjustment)
        ).quantize(PRICE, rounding=ROUND_CEILING if side == "acquire" else ROUND_FLOOR)
        if price <= 0:
            raise AppError(422, "paper_invalid_price", "Adjusted virtual price must be positive.")
        value = amount(price * quantity, ROUND_CEILING if side == "acquire" else ROUND_FLOOR)
        fee = amount(value * costs.fee_percent / 100, ROUND_CEILING)
        fixed = amount(costs.fixed_cost)
        adjustment_cost = amount(abs(price - reference_price) * quantity, ROUND_CEILING)
        current = account.positions.get(symbol, Position())
        removed, realized = Decimal(0), None
        if side == "acquire":
            delta = -(value + fee + fixed)
            if account.cash + delta < 0:
                raise AppError(
                    422,
                    "paper_insufficient_cash",
                    "Insufficient virtual cash including simulated costs.",
                )
            position = Position(
                quantity=current.quantity + quantity,
                basis=amount(current.basis - delta),
                realized=current.realized,
            )
        else:
            if quantity > current.quantity:
                raise AppError(
                    422,
                    "paper_insufficient_holdings",
                    "A virtual disposal cannot exceed the quantity already held.",
                )
            delta = value - fee - fixed
            if delta < 0 or account.cash + delta < 0:
                raise AppError(
                    422,
                    "paper_insufficient_cash",
                    "Simulated disposal costs exceed available proceeds.",
                )
            removed = (
                current.basis
                if quantity == current.quantity
                else amount(current.basis * quantity / current.quantity)
            )
            realized = amount(delta - removed)
            position = Position(
                quantity=current.quantity - quantity,
                basis=amount(current.basis - removed),
                realized=amount(current.realized + realized),
            )
        new = Account(
            cash=amount(account.cash + delta),
            positions={**account.positions, symbol: position},
            costs=amount(account.costs + fee + fixed + adjustment_cost),
            fees=amount(account.fees + fee + fixed),
            adjustments=amount(account.adjustments + adjustment_cost),
            realized=amount(account.realized + (realized or 0)),
            transactions=account.transactions + 1,
            positive=account.positive + int(realized is not None and realized > 0),
            negative=account.negative + int(realized is not None and realized < 0),
            neutral=account.neutral + int(realized is not None and realized == 0),
        )
        return Fill(
            quantity=quantity,
            reference_price=reference_price,
            simulated_price=price,
            gross_value=value,
            fee=fee,
            fixed_cost=fixed,
            price_adjustment=adjustment_cost,
            total_cost=amount(fee + fixed + adjustment_cost),
            cash_delta=amount(delta),
            basis_removed=removed,
            realized=realized,
            account=new,
        )


def value_account(account: Account, at: datetime, prices: dict[str, Decimal]) -> Valuation:
    with localcontext() as context:
        context.prec = 80
        holdings, warnings, market, basis = {}, [], Decimal(0), Decimal(0)
        for symbol, position in sorted(account.positions.items()):
            if position.quantity == 0:
                continue
            price = prices.get(symbol)
            valid = price is not None and price.is_finite() and price > 0
            marked = amount(position.quantity * price) if valid else None
            holdings[symbol] = {
                "quantity": str(position.quantity),
                "basis": str(position.basis),
                "valuationPrice": str(price) if valid else None,
                "marketValue": str(marked) if marked is not None else None,
                "realized": str(position.realized),
            }
            if marked is None:
                warnings.append(f"Eligible historical valuation is unavailable for {symbol}.")
            else:
                market += marked
                basis += position.basis
        complete = not warnings
        return Valuation(
            at=at,
            complete=complete,
            cash=account.cash,
            holdings_value=amount(market) if complete else None,
            equity=amount(account.cash + market) if complete else None,
            unrealized=amount(market - basis) if complete else None,
            holdings=holdings,
            warnings=tuple(warnings),
        )


def performance(account: Account, starting: Decimal, points: list[Valuation]) -> dict[str, object]:
    with localcontext() as context:
        context.prec = 80
        peak, maximum, curve = starting, Decimal(0), []
        resolved = {
            point.at: point for point in sorted(points, key=lambda item: (item.at, item.complete))
        }
        ordered = sorted(resolved.values(), key=lambda item: item.at)
        eligible_count = sum(point.complete and point.equity is not None for point in ordered)
        for point in ordered:
            drawdown = None
            if point.complete and point.equity is not None:
                peak = max(peak, point.equity)
                drawdown = amount((peak - point.equity) / peak * 100) if peak > 0 else None
                if drawdown is not None:
                    maximum = max(maximum, drawdown)
            curve.append(
                {
                    "at": point.at.isoformat(),
                    "equity": str(point.equity) if point.equity is not None else None,
                    "drawdownPercent": str(drawdown) if drawdown is not None else None,
                    "complete": point.complete,
                }
            )
        ending = ordered[-1].equity if ordered and ordered[-1].complete else None
        return {
            "startingEquity": str(starting),
            "endingEquity": str(ending) if ending is not None else None,
            "netReturnPercent": str(amount((ending - starting) / starting * 100))
            if ending is not None and starting > 0
            else None,
            "grossReturnPercent": str(amount((ending + account.costs - starting) / starting * 100))
            if ending is not None and starting > 0
            else None,
            "realized": str(account.realized),
            "unrealized": str(ordered[-1].unrealized)
            if ordered and ordered[-1].unrealized is not None
            else None,
            "totalCosts": str(account.costs),
            "feesAndFixedCosts": str(account.fees),
            "priceAdjustmentCosts": str(account.adjustments),
            "transactionCount": account.transactions,
            "positiveDisposals": account.positive,
            "negativeDisposals": account.negative,
            "neutralDisposals": account.neutral,
            "maximumDrawdownPercent": str(maximum) if eligible_count and starting > 0 else None,
            "incompleteValuations": sum(not item.complete for item in points),
            "curve": curve,
            "warnings": list(WARNINGS),
            "grossDefinition": "Same user-defined quantities and closing marks with recorded costs added back as idle cash; not a separately affordable strategy.",
            "outcomeCountDefinition": "Positive/negative/neutral counts describe realized disposals, including partial disposals, not independent trading episodes.",
        }
