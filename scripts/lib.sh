#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd -P)"
API_DIR="${ROOT_DIR}/apps/api"
WEB_DIR="${ROOT_DIR}/apps/web"

api_venv_is_usable() {
  local venv_dir="$1"
  [ -f "${venv_dir}/pyvenv.cfg" ] &&
    [ -x "${venv_dir}/bin/python" ] &&
    (
      unset VIRTUAL_ENV
      set +u
      source "${venv_dir}/bin/activate"
      [ "${VIRTUAL_ENV:-}" = "${venv_dir}" ]
    ) >/dev/null 2>&1 &&
    "${venv_dir}/bin/python" -I -c 'import pip, sys; raise SystemExit(sys.version_info < (3, 12) or sys.prefix == sys.base_prefix)' >/dev/null 2>&1
}

ensure_api_venv() (
  local venv_dir="${API_DIR}/.venv"
  local lock_dir="${venv_dir}.lock"
  local backup_dir python_command dependency_hash stamp

  if ! mkdir "${lock_dir}"; then
    printf 'Cannot acquire Python environment lock at %s. If no setup is running, remove the empty lock directory and retry.\n' "${lock_dir}" >&2
    return 1
  fi
  trap 'rmdir "${lock_dir}"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM

  if ! api_venv_is_usable "${venv_dir}"; then
    if command -v python3.12 >/dev/null 2>&1; then
      python_command=python3.12
    elif python3 -I -c 'import sys; raise SystemExit(sys.version_info < (3, 12))' >/dev/null 2>&1; then
      python_command=python3
      printf 'Python 3.12 was not found on PATH. Creating the environment with %s.\n' "$(python3 --version)" >&2
    else
      printf 'Install Python 3.12 and make python3.12 available on PATH.\n' >&2
      return 1
    fi

    if [ -e "${venv_dir}" ] || [ -L "${venv_dir}" ]; then
      mkdir -p "${API_DIR}/.venv-backups" || return 1
      backup_dir="$(mktemp -d "${API_DIR}/.venv-backups/recovery.XXXXXXXX")" || return 1
      mv "${venv_dir}" "${backup_dir}/.venv" || return 1
      printf 'Saved the unusable Python environment at %s/.venv.\n' "${backup_dir}" >&2
    fi
    "${python_command}" -m venv "${venv_dir}" || return 1
  fi

  dependency_hash="$("${venv_dir}/bin/python" -I -c 'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "${API_DIR}/pyproject.toml")" || return 1
  stamp="${venv_dir}/.quantrift-dev-dependencies"
  if [ ! -f "${stamp}" ] || [ "$(<"${stamp}")" != "${dependency_hash}" ] ||
    ! "${venv_dir}/bin/python" -I -m uvicorn --version >/dev/null 2>&1; then
    "${venv_dir}/bin/python" -I -m pip install -e "${API_DIR}[dev]" || return 1
    printf '%s\n' "${dependency_hash}" > "${stamp}"
  fi
)

ensure_web_deps() {
  cd "${WEB_DIR}"
  if [ -f package-lock.json ]; then
    npm ci
  else
    npm install
  fi
}
