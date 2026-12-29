#!/bin/bash
# Paste into "User data" when launching an Ubuntu 24.04 EC2 instance. Runs once as root.
# Progress: /var/log/cloud-init-output.log
set -euxo pipefail

# The website build needs more memory than a small instance has.
if [ ! -f /swapfile ]; then
  fallocate -l 3G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

apt-get update
apt-get install -y docker.io docker-compose-v2 docker-buildx git curl
git clone --depth 1 https://github.com/Vaibhav1067/QuantPair.git /opt/quantpair

# Every boot: work out the current public address, get HTTPS for it, and (re)start the site.
# sslip.io is a public DNS service that maps 1-2-3-4.sslip.io to 1.2.3.4, so no domain is needed.
cat > /usr/local/bin/quantpair-up <<'UP'
#!/bin/bash
set -euo pipefail
TOKEN=$(curl -fsS -X PUT http://169.254.169.254/latest/api/token -H "X-aws-ec2-metadata-token-ttl-seconds: 60")
IP=$(curl -fsS -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4)
export SITE_ADDRESS="${IP//./-}.sslip.io"
cd /opt/quantpair/deploy
docker compose up -d "$@"
echo "QuantPair: https://$SITE_ADDRESS"
UP
chmod +x /usr/local/bin/quantpair-up
ln -sf /usr/local/bin/quantpair-up /var/lib/cloud/scripts/per-boot/quantpair-up
quantpair-up --build
