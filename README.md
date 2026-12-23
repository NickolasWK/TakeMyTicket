# TakeMyTicket

Облачный сервис электронных билетов и QR-регистрации на локальные мероприятия (лекции, митапы, хакатоны, воркшопы).

---

## 1. Стек технологий и версии

| Компонент | Технология и версия | Назначение |
|---|---|---|
| **Web / Backend (SSR)** | Python `3.12`, **Django `5.1.x`**, **Gunicorn `23.x`** | Маршрутизация, HTML-шаблоны, формы, CSRF, *stateless* cookie-сессии организаторов |
| **База данных + Serverless** | **Yandex Serverless YDB** (`ydb >= 3.18.0`, YQL) | Основное хранилище (3 таблицы: `organizers`, `events`, `registrations`), транзакционная защита от овербукинга |
| **Доп. Serverless (опц.)** | **Yandex Cloud Functions** (`python312`, `qrcode[pil]`, `Pillow`) | Генерация PNG QR-билетов и загрузка в приватный бакет |
| **Объектное хранилище** | **Yandex Object Storage** (`boto3 >= 1.35.0`, S3 API) | Публичный бакет (`static/*`, афиши `covers/*`), приватный бакет (QR-билеты `qr/*` по Presigned URL) |
| **Балансировка и сеть** | **Yandex Application Load Balancer (ALB)** + **Yandex VPC** | L7-маршрутизация, health check `/health`, изоляция ВМ в приватной подсети за NAT Gateway |
| **IaC и провижининг** | **Terraform `>= 1.5.0`** (`yandex-cloud/yandex = 0.259.0`) + **Cloud-init** | Декларативное описание всей инфраструктуры, настройка Nginx + systemd на Ubuntu 24.04 LTS |
| **Наблюдаемость** | **Yandex Monium (Monitoring)** | Дашборд `TakeMyTicket Operations` (ALB, CPU, YDB RU) и алерты в Telegram/Email |

---

## 2. Локальный запуск (для разработки и проверки)

### Вариант А - быстрый запуск и автотесты без Docker (в памяти)
Подходит для проверки CRUD, логики Check-In, шаблонов и юнит-тестов:

```bash
cd TakeMyTicket
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS:        source .venv/bin/activate
pip install -r app/requirements.txt

# Запуск юнит-тестов (все 8+ проверок CRUD, овербукинга, QR, Cloud Function)
python app/manage.py test tests

# Или запуск локального веб-интерфейса в памяти с демо-данными (без Docker):
python scripts/run_local_demo.py
```

### Вариант Б - полный локальный стенд с Docker (`ydb-local` + `MinIO`)
1. Поднимите локальные эмуляторы **YDB** и **S3 (MinIO)**:
   ```bash
   docker compose up -d
   ```
2. Скопируйте `app/.env.example` -> `app/.env` (значения по умолчанию уже настроены на `localhost:2136` и `localhost:9000`):
   ```bash
   cp app/.env.example app/.env
   ```
3. Инициализируйте схему YDB и демо-мероприятия:
   ```bash
   python scripts/init_ydb.py
   ```
4. Загрузите статику с корректными MIME-типами в локальный бакет MinIO (опционально, для проверки S3):
   ```bash
   python scripts/upload_static.py
   ```
5. Запустите сервер разработки:
   ```bash
   python app/manage.py runserver 0.0.0.0:8000
   ```
   - Афиша: `http://localhost:8000/`
   - Кабинет организатора: `http://localhost:8000/organizer/login/` (`organizer@takemyticket.local` / `ChangeMe123!`)
   - MinIO Console: `http://localhost:9001` (`minioadmin` / `minioadmin`)

---

## 3. Развёртывание в Yandex Cloud

### Предварительные требования
- Установлены **Yandex Cloud CLI (`yc`)**, **Terraform `>= 1.5.0`**, **OpenSSH** (`ssh`, `scp`).
- Активирован платёжный аккаунт и создан каталог (`folder_id`).
- Сгенерирована SSH-пара (например, `ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519`).

### Шаг 1. Подготовьте переменные Terraform
1. Перейдите в `terraform/` и скопируйте шаблон переменных:
   ```bash
   cd terraform
   cp terraform.tfvars.example terraform.tfvars
   ```
2. Заполните `terraform.tfvars`:
   - `cloud_id` и `folder_id` (узнать: `yc config list`)
   - `admin_cidr` - **ваш публичный IP** с маской `/32` (например, `203.0.113.10/32`, чтобы закрыть SSH от всего интернета)
   - `ssh_public_key_path` - путь к `.pub` файлу (публичному ключу!)

### Шаг 2. Авторизуйтесь и проверьте Terraform
```bash
# Linux / macOS / Git Bash:
export YC_TOKEN=$(yc iam create-token)

# Windows PowerShell:
# $env:YC_TOKEN = yc iam create-token

terraform init
terraform fmt -check -recursive
terraform validate
terraform plan -var-file="terraform.tfvars"
```

### Шаг 3. Разверните облачную инфраструктуру
```bash
terraform apply -var-file="terraform.tfvars"
```
Terraform создаст:
- **VPC** `10.10.0.0/16` (подсети `public-a` и `private-app-a`, NAT Gateway, Security Groups `sg-alb`, `sg-backend`, `sg-bastion`);
- **2 бакета Object Storage** (публичный для статики/афиш и полностью приватный для QR-билетов);
- **Serverless YDB** (`provisioned_rcu_limit = 0`, оплата только за запросы);
- **ВМ приложения** (Ubuntu 24.04 LTS, `standard-v3`, 2 vCPU, 4 ГБ RAM, 20 ГБ `network-ssd`, настройка через `cloud-init.yaml.tftpl`) + мини-бастион для SSH;
- **HTTP Cloud Function** `qr-generator` (доступна только сервисному аккаунту бэкенда);
- **Application Load Balancer (ALB)** со статическим публичным IP и проверкой `/health`;
- **Дашборд Yandex Monium** (`TakeMyTicket - Operations`).

### Шаг 4. Сгенерируйте конфиг и загрузите статику с MIME-типами
Из корня `TakeMyTicket/`:
```bash
python scripts/render_cloud_env.py
```
Скрипт прочитает `terraform output -json` и создаст `app/.env.cloud` и `scripts/.deploy_targets.json` (оба в `.gitignore`). При желании измените `DEFAULT_ORGANIZER_PASSWORD` внутри `app/.env.cloud`.

Загрузите CSS/JS/SVG в публичный бакет (с явными `Content-Type` и `Cache-Control`):
```bash
python scripts/upload_static.py --from-targets
```

### Шаг 5. Выкатите приложение на ВМ и инициализируйте YDB
Через Git Bash / WSL / Linux / macOS:
```bash
chmod +x scripts/deploy_app.sh
./scripts/deploy_app.sh ~/.ssh/id_ed25519
```
Скрипт автоматически:
1. Дождётся `cloud-init status --wait` (через `bastion` по `ProxyJump`).
2. Скопирует код `app/` и секретный `app/.env.cloud` в `/etc/takemyticket/app.env` (без хранения секретов в `user-data`!).
3. Создаст virtualenv, установит зависимости из `requirements.txt`.
4. Запустит `scripts/init_ydb.py` (создаст 3 таблицы в Serverless YDB и демо-события).
5. Запустит `takemyticket.service` (`Gunicorn`) и проверит `http://localhost/health`.

### Шаг 6. Настройте алерты в Yandex Monium
Запустите подсказку и заведите 4 алерта + Telegram/Email-канал в консоли:
```bash
bash scripts/create_alert.sh <ВАШ_FOLDER_ID>
```

### Шаг 7. Автоматическая проверка стенда (Smoke Test)
```bash
ALB_URL=$(cd terraform && terraform output -raw alb_url)
python scripts/smoke_test.py --base-url "$ALB_URL"
```

---

## 4. Экономия гранта Yandex Cloud

1. **По умолчанию включена 1 зона доступности (`enable_ha = false`)** - экономит 50% затрат на ВМ.
2. **Serverless YDB с `provisioned_rcu_limit = 0`** - нет почасовой оплаты простоя.
3. **Бастион с `core_fraction = 20`, 1 ГБ ОЗУ, `network-hdd`** - минимальный тариф; после деплоя бастион можно останавливать в консоли до следующего обновления кода.
4. **Режим максимальной экономии (без NAT Gateway):** если грант сильно ограничен, установите в `terraform.tfvars` `use_private_backend_subnet = false` - ВМ разместится в `public-a` с SSH строго по `admin_cidr`, а NAT Gateway создаваться не будет.
5. **Остановка/удаление:**
   ```bash
   cd terraform
   terraform destroy -var-file="terraform.tfvars"
   ```

---

## 5. Безопасность и публикация артефактов

- **В Git НЕ включаются:** `*.tfstate*`, `.terraform/`, `terraform.tfvars`, `.env*` (кроме `.env.example`), `scripts/.deploy_targets.json`, приватные SSH-ключи и сервисные ключи (`authorized_key.json`).
- **Публичный бакет** содержит только `static/*` и `covers/*` (причём `list = false`).
- **Приватный бакет** (`qr/*`) полностью закрыт от анонимного доступа; билеты открываются по временным **Presigned URL** (15 минут).
- **Cloud Function** `qr-generator` доступна только сервисному аккаунту бэкенда (`serverless.functions.invoker`).
- **Публикация артефактов:**
  - Статика: `scripts/upload_static.py` -> `takemyticket-public-*`.
  - Cloud Function: `data.archive_file` в `terraform/modules/function_qr` упаковывает `functions/qr_generator/`.
  - Приложение: `scripts/deploy_app.sh` доставляет релиз на ВМ и перезапускает `systemd`.

---