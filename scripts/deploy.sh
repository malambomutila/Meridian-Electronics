#!/usr/bin/env bash
# Rebuild images, push to ECR, and restart services on the EC2 instance.
# Usage: ./scripts/deploy.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "$ROOT/.env"

REGION="${DEFAULT_AWS_REGION:-eu-west-2}"
ACCOUNT="${AWS_ACCOUNT_ID:?}"
ECR_REGISTRY="${ACCOUNT}.dkr.ecr.${REGION}.amazonaws.com"
TAG="${IMAGE_TAG:-latest}"
INSTANCE_IP="${EC2_PUBLIC_IP:?EC2_PUBLIC_IP not set in .env}"
SSH_KEY="${SSH_KEY_PATH:?SSH_KEY_PATH not set in .env}"

echo "▶ ECR login"
aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "$ECR_REGISTRY"

echo "▶ Building backend"
docker build -f "$ROOT/backend/Dockerfile" \
  -t "$ECR_REGISTRY/meridian-backend:$TAG" "$ROOT"

echo "▶ Building frontend"
docker build -f "$ROOT/frontend/Dockerfile" \
  --build-arg BACKEND_URL="http://backend:8000" \
  -t "$ECR_REGISTRY/meridian-frontend:$TAG" "$ROOT"

echo "▶ Pushing images"
docker push "$ECR_REGISTRY/meridian-backend:$TAG"
docker push "$ECR_REGISTRY/meridian-frontend:$TAG"

echo "▶ Syncing compose files and Caddyfile to EC2"
ssh -i "$SSH_KEY" -o StrictHostKeyChecking=no "ec2-user@$INSTANCE_IP" \
  "sudo mkdir -p /opt/meridian && sudo chown -R ec2-user:ec2-user /opt/meridian"

# Write a minimal prod .env (no AWS creds — EC2 uses IAM role)
cat > /tmp/meridian-prod.env <<EOF
OPENAI_API_KEY=${OPENAI_API_KEY}
OPENAI_MODEL=gpt-4.1
SESSION_SECRET=${SESSION_SECRET}
ECR_REPOSITORY_URL=${ECR_REGISTRY}
EOF

scp -i "$SSH_KEY" -o StrictHostKeyChecking=no \
  /tmp/meridian-prod.env "ec2-user@$INSTANCE_IP:/opt/meridian/.env"
scp -i "$SSH_KEY" -o StrictHostKeyChecking=no \
  "$ROOT/docker-compose.prod.yml" "ec2-user@$INSTANCE_IP:/opt/meridian/docker-compose.yml"
scp -i "$SSH_KEY" -o StrictHostKeyChecking=no \
  "$ROOT/Caddyfile" "ec2-user@$INSTANCE_IP:/opt/meridian/Caddyfile"

echo "▶ Restarting on EC2 ($INSTANCE_IP)"
ssh -i "$SSH_KEY" -o StrictHostKeyChecking=no "ec2-user@$INSTANCE_IP" \
  "aws ecr get-login-password --region $REGION | docker login --username AWS --password-stdin $ECR_REGISTRY \
  && docker compose -f /opt/meridian/docker-compose.yml pull \
  && docker compose -f /opt/meridian/docker-compose.yml up -d --remove-orphans"

echo "✓ Deployed → https://${APP_DOMAIN:-$INSTANCE_IP}"
