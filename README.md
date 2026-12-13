# Getting started

# Dependencies
- MySQL Community Server (https://dev.mysql.com/downloads/mysql/)
- Python (implemented on 3.13.3)

## Installing python dependencies
- Create venv in the repo root ```python -m venv venv``` and activate it with ```.\venv\Scripts\activate``` on Windows or ```source venv/bin/activate``` on Linux/MacOS
- From the repo root run ```pip install -r ./ASSETS.txt```



## Building the database
- ```cd ./src/backend```
- ```flask db init``` (if you don't have migrations/ folder)
- ```flask db migrate```
- ```flask db upgrade```

## Building documentation
- From repo root run ```python -m sphinx -E -a -b html docs docs/_build```

