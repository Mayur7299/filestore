# FileStore — AWS Full-Stack File Upload App

A production-ready file upload & storage application built on AWS with Python (Flask), EC2, RDS (PostgreSQL), and S3.

## Architecture

```
Internet → ALB (port 80/443)
               ↓
         EC2 (Flask/Gunicorn, port 5000)
          ↙              ↘
RDS PostgreSQL         S3 Bucket
(file metadata,        (actual files,
 users, auth)           private, encrypted)
```

## Features

- **User auth** — Register / login with hashed passwords (Werkzeug)
- **Drag-and-drop upload** with real-time progress bar
- **Multi-file support** — upload several files in one go
- **File management** — list, download (pre-signed S3 URLs), delete
- **Type & size validation** — images, PDF, text, CSV, ZIP, JSON, MP4, MP3 (up to 100 MB)
- **S3 server-side encryption** (AES-256) on every upload
- **IAM instance profile** — EC2 accesses S3 without hard-coded credentials
- **ALB health check** at `/health`

---

## Prerequisites

| Tool | Version |
|------|---------|
| Python | 3.11+ |
| Terraform | 1.5+ |
| AWS CLI | 2.x (configured with `aws configure`) |

---

## Quick Start

### 1. Clone & initialize

```bash
git clone <repo-url>
cd aws-filestore

# Install local deps
./scripts/deploy.sh install-local

# Edit .env
cp app/.env.example app/.env
# Fill in DB_HOST, S3_BUCKET etc (for local dev point to real AWS resources)

# Run locally
cd app
source .venv/bin/activate
python app.py       # → http://localhost:5000
```

### 2. Deploy to AWS

```bash
# Step 1 — initialize Terraform (you'll be prompted for DB password & Flask secret)
./scripts/deploy.sh init

# Step 2 — preview what will be created
./scripts/deploy.sh plan

# Step 3 — deploy (~5 min; RDS takes longest)
./scripts/deploy.sh apply

# The ALB URL is printed at the end — open it in your browser
```

### 3. SSH into EC2

```bash
./scripts/deploy.sh ssh
# Check app logs:
sudo journalctl -u filestore -f
```

### 4. Tear down

```bash
./scripts/deploy.sh destroy
```

---

## Project Structure

```
aws-filestore/
├── app/
│   ├── app.py              # Flask application
│   ├── requirements.txt
│   ├── .env.example
│   └── templates/
│       ├── dashboard.html
│       ├── login.html
│       └── register.html
├── terraform/
│   ├── main.tf             # All AWS resources
│   ├── variables.tf
│   └── outputs.tf
└── scripts/
    └── deploy.sh
```

---

## AWS Resources Created

| Resource | Purpose | Approx Cost/mo |
|----------|---------|----------------|
| EC2 `t3.small` | App server | ~$15 |
| RDS `db.t3.micro` PostgreSQL | Metadata DB | ~$15 |
| S3 bucket | File storage | ~$0.023/GB |
| ALB | Load balancer | ~$17 |
| VPC, subnets, SGs | Networking | Free |

**Tip:** Stop EC2 + RDS when not in use to save money.

---

## Environment Variables

| Variable | Description |
|----------|-------------|
| `SECRET_KEY` | Flask session signing key |
| `S3_BUCKET` | S3 bucket name |
| `AWS_REGION` | AWS region (default: `us-east-1`) |
| `DB_HOST` | RDS endpoint |
| `DB_NAME` | Database name |
| `DB_USER` | DB username |
| `DB_PASSWORD` | DB password |
| `MAX_UPLOAD_MB` | Max upload size (default: `100`) |

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/` | Dashboard (auth required) |
| `POST` | `/upload` | Upload file (multipart, JSON response) |
| `GET` | `/download/<id>` | Redirect to pre-signed S3 URL |
| `POST` | `/delete/<id>` | Delete file from S3 + DB |
| `GET` | `/health` | Health check (DB + app) |
| `GET/POST` | `/login` | Login |
| `GET/POST` | `/register` | Register |
| `GET` | `/logout` | Logout |

---

## Security Notes

- Files stored **privately** in S3 (all public access blocked)
- Downloads use **pre-signed URLs** (expire in 5 minutes)
- Passwords hashed with **PBKDF2-HMAC-SHA256** via Werkzeug
- S3 objects encrypted at rest with **AES-256**
- EC2 uses **IAM Instance Profile** — no AWS credentials in code
- RDS in **private subnets** (not internet-accessible)
- In production: restrict SSH SG rule to your IP, enable HTTPS on ALB

---

## Extending the Project

- **HTTPS** — Add an ACM certificate to the ALB listener and change port to 443
- **Auto Scaling** — Replace the single EC2 with an ASG + launch template
- **CDN** — Add CloudFront in front of the ALB for caching & global speed
- **Email notifications** — Use SES to email users when uploads complete
- **Virus scanning** — Trigger a Lambda on S3 `ObjectCreated` events to scan with ClamAV
