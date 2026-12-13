# Getting started

## Dependencies
- MySQL Community Server (https://dev.mysql.com/downloads/mysql/)
- Python (implemented on 3.13.3)

## Installing python dependencies
- Create venv in the repo root ```python -m venv venv``` and activate it with ```.\venv\Scripts\activate``` on Windows or ```source venv/bin/activate``` on Linux/MacOS
- From the repo root run ```pip install -r ./ASSETS.txt```

## Building the database
- `mysql - u <root user name> -p`
- `CREATE DATABASE <db name> CHARACTER SET utf8mb4;`
- `CREATE USER '<db user>'@'localhost' IDENTIFIED BY '<password>';`
- `GRANT ALL PRIVILEGES ON <db name>.* TO '<db user>'@'localhost';`
- `exit`
- Create .env file in `./src/backend`
- Paste `DATABASE_URL=mysql+pymysql://<db user>:<password>@localhost/<db name>`, change values in `<>` to previously selected ones.
- ```cd ./src/backend```
- ```flask db init``` (if you don't have migrations/ folder)
- ```flask db migrate```
- ```flask db upgrade```

## Building documentation
- From repo root run ```python -m sphinx -E -a -b html docs docs/_build```

## Running automated unit tests
- `mysql - u <root user name> -p`
- `CREATE DATABASE <test db name> CHARACTER SET utf8mb4;` - db name MUST end in '_test'
- `GRANT ALL PRIVILEGES ON <test db name>.* TO '<db user>'@'localhost';` - use the same user used for building the db. 
- `exit`
- Create .env file in `./src/backend`
- Paste `DATABASE_URL=mysql+pymysql://<db user>:<password>@localhost/<test db name>`, change values in `<>` to previously selected ones.
- From repo root run `pytest`