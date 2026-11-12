import { getServerApiProxyEnv } from "@/config/serverEnv";
import {
  isTrustedMutationRequest,
  untrustedOriginResponse,
} from "../auth/origin";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 40;

const maximumBodyBytes = 3_100_000;
const responseHeaders = {
  "cache-control": "no-store",
  "referrer-policy": "no-referrer",
};

export async function POST(request: Request): Promise<Response> {
  if (!isTrustedMutationRequest(request)) return untrustedOriginResponse();
  const contentType = request.headers.get("content-type") || "";
  if (!contentType.startsWith("multipart/form-data;") || !request.body) {
    return errorResponse(400, "Choose a screenshot or enter a chart link.");
  }
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let length = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      length += value.byteLength;
      if (length > maximumBodyBytes) {
        await reader.cancel();
        return errorResponse(413, "Choose a screenshot smaller than 3 MB.");
      }
      chunks.push(value);
    }
    const body = new Uint8Array(length);
    let offset = 0;
    for (const chunk of chunks) {
      body.set(chunk, offset);
      offset += chunk.byteLength;
    }
    const response = await fetch(
      `${getServerApiProxyEnv().apiBaseUrl}/chart-setups/preview`,
      {
        method: "POST",
        headers: { "content-type": contentType, accept: "application/json" },
        body,
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.any([request.signal, AbortSignal.timeout(35_000)]),
      },
    );
    return new Response(response.body, {
      status: response.status,
      headers: { ...responseHeaders, "content-type": "application/json" },
    });
  } catch {
    return errorResponse(
      502,
      "Chart analysis is unavailable right now. Please try again shortly.",
    );
  } finally {
    reader.releaseLock();
  }
}

function errorResponse(status: number, message: string): Response {
  return Response.json(
    { error: { message } },
    { status, headers: responseHeaders },
  );
}
