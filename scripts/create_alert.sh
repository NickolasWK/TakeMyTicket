#!/usr/bin/env bash
set -euo pipefail

# Helper script showing how to configure Yandex Monitoring (Monium) alerts via Console / CLI.
# Because Terraform's yandex provider manages dashboards (yandex_monitoring_dashboard),
# notification channels and alert rules are typically created via YC Console or REST/CLI.

FOLDER_ID="${1:-${YC_FOLDER_ID:-}}"
if [[ -z "$FOLDER_ID" ]]; then
  echo "Usage: $0 <FOLDER_ID>"
  exit 1
fi

echo "=== Рекомендуемые алерты в Yandex Monium / Monitoring (каталог: $FOLDER_ID) ==="
cat <<'EOF'
1. Создайте канал уведомлений (Monitoring -> Каналы уведомлений -> Создать канал):
   - Имя: takemyticket-alerts
   - Тип: Telegram (или Email) — подтвердите подписку в боте / по почте.

2. Создайте 4 алерта (Monitoring -> Алерты -> Создать алерт):
   a) TMT-ALB-5xx-Spike
      Запрос: series_sum({service="application-load-balancer", name="http_requests_total", status="5xx"})
      Окно оценки: 2 минуты | Порог ALARM: > 3 (или > 5%)

   b) TMT-Backend-Unhealthy
      Запрос: {service="application-load-balancer", name="target_group_healthy_targets"}
      Окно оценки: 1 минута | Порог ALARM: < 1

   c) TMT-YDB-Errors
      Запрос: series_sum({service="ydb", name="api.errors_count"})
      Окно оценки: 5 минут | Порог ALARM: >= 1

   d) TMT-VM-High-CPU
      Запрос: {service="compute", name="cpu_utilization"}
      Окно оценки: 5 минут | Порог WARN: > 75 | Порог ALARM: > 90

3. Тест срабатывания на защите:
   - На ВМ выполните: sudo systemctl stop takemyticket
   - Сделайте 5-10 запросов к ALB -> получите 502 Bad Gateway
   - Покажите скачок на дашборде TakeMyTicket Operations и пришедшее уведомление в Telegram/Email
   - Верните сервис: sudo systemctl start takemyticket
EOF
