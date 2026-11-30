# Восстановление из бэкапа

Файлы скачиваются из темы «Бэкапы» в Telegram (или берутся из `/var/backups/eltorto/spool/`, если сервер ещё жив).

## 1. Проверить файл

Для БД хеш указан в подписи к файлу:

```
sha256sum eltorto_db_20261201_033000.dump
```

Для фото сначала склеить части (количество может быть любым, ориентируйтесь на `partNNofMM` в именах), потом сверить хеш архива из подписи:

```
cat eltorto_storage_20261201_034000.tar.gz.part* > eltorto_storage_20261201_034000.tar.gz
sha256sum eltorto_storage_20261201_034000.tar.gz
```

## 2. Поднять пустую инфраструктуру

На сервере, из корня проекта:

```
cd infra
docker compose up -d postgres
docker compose ps
```

Дождаться статуса `healthy`.

## 3. Восстановить БД

```
docker exec -i eltorto_postgres pg_restore -U postgres -d eltorto_pg --clean --if-exists < eltorto_db_20261201_033000.dump
```

Проверка:

```
docker exec -it eltorto_postgres psql -U postgres -d eltorto_pg -c "select count(*) from \"Cakes\"; select count(*) from \"Orders\"; select count(*) from \"Testimonials\";"
```

Если база пустая и `pg_restore` ругается на отсутствующие объекты — сначала прогнать миграции:

```
docker compose up -d api
docker compose logs -f api
```

## 4. Восстановить фото

Архив содержит каталог `storage/`, распаковывается в корень проекта:

```
tar -xzf eltorto_storage_20261201_034000.tar.gz -C /root/eltorto.ru
```

Проверка:

```
find /root/eltorto.ru/storage -type f | wc -l
curl -I https://eltorto.ru/storage/<любой файл>
```

## 5. Вернуть остальное

В архив бэкапа не входят:

- `infra/.env` — из менеджера паролей;
- SSL (`infra/ssl`, `/etc/letsencrypt`) — выпустить заново через certbot;
- `infra/nginx/*.conf`, `ban.conf` — из репозитория;
- `pgdata` — не нужен, есть логический дамп.

## 6. Поднять всё

```
cd infra
docker compose up -d
```

Проверить: главная, каталог, картинки, админка, оформление тестового заказа, SMTP.

## Если сервер недоступен

Telegram-клиент позволяет скачать файлы из истории чата и с телефона, и с десктопа. Файлы хранятся в облаке Telegram, доступ к серверу для этого не нужен.
