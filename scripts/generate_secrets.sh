#!/usr/bin/env bash
# Generate secret keys for the backend .env file.
set -euo pipefail

command -v openssl >/dev/null 2>&1 || {
  echo "Error: openssl is required."
  exit 1
}

echo "JobJab Secret Generator"
echo ""
echo "JWT_SECRET_KEY=$(openssl rand -hex 32)"
echo ""
echo "Copy the value above into your .env file."
echo "Never commit these values to version control."
