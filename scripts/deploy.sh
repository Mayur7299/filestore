#!/usr/bin/env bash
# deploy.sh — Full deployment helper
# Usage: ./scripts/deploy.sh [init|plan|apply|ssh|destroy]
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
TF_DIR="$APP_DIR/terraform"

command_exists() { command -v "$1" &>/dev/null; }

check_deps() {
  for dep in terraform aws python3; do
    if ! command_exists "$dep"; then
      echo "ERROR: '$dep' not found. Please install it." >&2
      exit 1
    fi
  done
  echo "✓ All dependencies found"
}

tf_vars_prompt() {
  if [[ ! -f "$TF_DIR/terraform.tfvars" ]]; then
    echo ""
    echo "Creating terraform.tfvars — please provide values:"
    read -rp "  DB password:    " db_pass
    read -rp "  Flask secret:   " flask_secret
    cat > "$TF_DIR/terraform.tfvars" <<EOF
db_password = "$db_pass"
secret_key  = "$flask_secret"
EOF
    echo "  → Saved to terraform.tfvars"
  fi
}

case "${1:-help}" in
  init)
    check_deps
    tf_vars_prompt
    terraform -chdir="$TF_DIR" init
    ;;
  plan)
    terraform -chdir="$TF_DIR" plan
    ;;
  apply)
    terraform -chdir="$TF_DIR" apply
    echo ""
    echo "================================================"
    echo "  Deployment complete!"
    echo "  App URL:"
    terraform -chdir="$TF_DIR" output alb_dns_name
    echo "================================================"
    ;;
  ssh)
    EC2_IP=$(terraform -chdir="$TF_DIR" output -raw ec2_public_ip)
    echo "Connecting to $EC2_IP …"
    ssh -o StrictHostKeyChecking=no ec2-user@"$EC2_IP"
    ;;
  destroy)
    echo "WARNING: This will destroy ALL resources. Type 'yes' to confirm:"
    read -r confirm
    if [[ "$confirm" == "yes" ]]; then
      terraform -chdir="$TF_DIR" destroy -auto-approve
    else
      echo "Aborted."
    fi
    ;;
  install-local)
    # Local dev setup
    cd "$APP_DIR/app"
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    echo ""
    echo "Local dev setup done!"
    echo "  1. Copy app/.env.example → app/.env and fill in your values"
    echo "  2. Run: cd app && source .venv/bin/activate && python app.py"
    ;;
  *)
    echo "FileStore Deployment Script"
    echo ""
    echo "Commands:"
    echo "  ./scripts/deploy.sh init          — Init Terraform"
    echo "  ./scripts/deploy.sh plan          — Preview infrastructure changes"
    echo "  ./scripts/deploy.sh apply         — Deploy to AWS"
    echo "  ./scripts/deploy.sh ssh           — SSH into EC2"
    echo "  ./scripts/deploy.sh destroy       — Tear down everything"
    echo "  ./scripts/deploy.sh install-local — Set up local dev environment"
    ;;
esac
