# AI Enhance Backend (Phase 1)

FastAPI proxy: iOS app -> this backend -> Replicate (nightmareai/real-esrgan) -> back.
Local filesystem storage. Async via webhook (prod) + poller (safety net / local dev).

## Run locally (macOS)

    cd aienhance-backend
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env
    # edit .env -> set REPLICATE_API_TOKEN (leave PUBLIC_BASE_URL empty locally)
    uvicorn app.main:app --reload --port 8000
    # or: ./scripts/run_local.sh

Local dev needs NO tunnel: images are sent to Replicate as base64 and the poller
reconciles job status. (A tunnel is only needed if you want live webhooks locally.)

## Test every endpoint (before wiring the iOS app)

    # health
    curl -s http://localhost:8000/healthz

    # standalone upload
    curl -s -F "file=@sample.jpg;type=image/jpeg" http://localhost:8000/v1/uploads

    # enhance (scale 2 or 4, optional face enhancement)
    curl -s -F "file=@sample.jpg;type=image/jpeg" -F "scale=4" \
         -F "face_enhance=true" -F "mode=standard" http://localhost:8000/v1/enhance
    # -> {"jobId":"...","status":"processing","resultUrl":null,"error":null}

    # poll status
    curl -s http://localhost:8000/v1/enhance/JOB_ID

    # download result when status == succeeded
    curl -s http://localhost:8000/v1/enhance/JOB_ID/image -o enhanced.png

    # webhook (prod path; dev has no signature requirement)
    curl -s -X POST http://localhost:8000/hooks/replicate \
      -H 'Content-Type: application/json' \
      -d '{"id":"PRED_ID","status":"succeeded","output":"https://.../out.png"}'

    # or run the scripted test:
    BASE=http://localhost:8000 IMG=./sample.jpg ./scripts/test_endpoints.sh

## Deploy to Ubuntu VPS (nginx + HTTPS)

    # 1. copy code
    sudo mkdir -p /opt/aienhance-backend
    sudo rsync -a --exclude .venv --exclude storage ./ /opt/aienhance-backend/
    cd /opt/aienhance-backend

    # 2. venv + deps
    sudo apt update && sudo apt install -y python3-venv python3-pip nginx
    sudo python3 -m venv .venv
    sudo .venv/bin/pip install -r requirements.txt

    # 3. env (set REPLICATE_API_TOKEN and PUBLIC_BASE_URL=https://api.yourdomain.com)
    sudo cp .env.example .env && sudo nano .env
    sudo chown -R www-data:www-data /opt/aienhance-backend

    # 4. systemd service
    sudo cp deploy/aienhance.service /etc/systemd/system/aienhance.service
    sudo systemctl daemon-reload
    sudo systemctl enable --now aienhance
    sudo systemctl status aienhance

    # 5. nginx site (edit server_name first)
    sudo cp deploy/nginx.conf /etc/nginx/sites-available/aienhance
    sudo ln -s /etc/nginx/sites-available/aienhance /etc/nginx/sites-enabled/aienhance
    sudo nginx -t && sudo systemctl reload nginx

    # 6. HTTPS via Let's Encrypt
    sudo apt install -y certbot python3-certbot-nginx
    sudo certbot --nginx -d api.yourdomain.com
    # certbot adds the 443 server block and auto-renews

    # 7. point the iOS app's EnhancementProvider.backendBaseURL at https://api.yourdomain.com

## Phase 2 (later)
App Attest, RevenueCat entitlement checks, Redis/Postgres job store, Cloudflare R2.
