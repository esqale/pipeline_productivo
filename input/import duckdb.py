import duckdb

con = duckdb.connect("baseline_optuna.db", read_only=True)
print(con.sql("SHOW TABLES").df())