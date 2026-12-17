\getenv app_password APP_DB_PASSWORD
CREATE ROLE fitmvp LOGIN PASSWORD :'app_password';
GRANT CONNECT ON DATABASE fitmvp TO fitmvp;
GRANT USAGE, CREATE ON SCHEMA public TO fitmvp;
