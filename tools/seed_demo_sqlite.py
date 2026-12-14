"""Create a SYNTHETIC attendance database (SQLite) for local UI development. No client data.

    python tools/seed_demo_sqlite.py backend/demo.db
    SAMPLE_DB_URL=sqlite:///demo.db  (schema matches backend/mapping/sample_mapping.yaml)
"""
import random
import sqlite3
import sys
from datetime import date, datetime, timedelta

random.seed(7)
DEPTS = {"Engineering": 0.95, "Sales": 0.90, "Finance": 0.96, "Operations": 0.86, "Customer Support": 0.89, "HR": 0.97}
FIRST = "Aarav Diya Vihaan Anaya Kabir Isha Reyansh Meera Arjun Saanvi Rohan Tara Dev Nisha Ishaan Kavya Yash Riya Neil Pooja Karan Sneha Aditya Anika".split()
LAST = "Sharma Patel Mehta Iyer Nair Reddy Gupta Shah Verma Joshi Desai Kulkarni Singh Bose".split()
HOLIDAYS = {date(2026, 10, 20), date(2026, 11, 9), date(2026, 11, 10), date(2026, 11, 11)}


def main(path: str) -> None:
    con = sqlite3.connect(path)
    con.executescript("""
    DROP TABLE IF EXISTS employees; DROP TABLE IF EXISTS attendance_logs;
    CREATE TABLE employees (emp_code TEXT PRIMARY KEY, full_name TEXT, department TEXT, is_active INTEGER);
    CREATE TABLE attendance_logs (id INTEGER PRIMARY KEY, emp_code TEXT, work_date TEXT, in_time TEXT, out_time TEXT, status TEXT);
    """)
    emps, n = [], 0
    for dept, base in DEPTS.items():
        for _ in range(random.randint(8, 14)):
            n += 1
            emps.append((f"E{1000 + n}", f"{random.choice(FIRST)} {random.choice(LAST)}", dept, base, random.random() < 0.08))
    con.executemany("INSERT INTO employees VALUES (?,?,?,?)", [(e[0], e[1], e[2], 1) for e in emps])
    today = date.today()
    streaks = {e[0]: (today - timedelta(days=random.randint(3, 40)), random.randint(3, 5)) for e in random.sample(emps, 3)}
    chronic = {e[0] for e in random.sample(emps, 4)}
    for d in (today - timedelta(days=i) for i in range(400, -1, -1)):
        for code, _name, _dept, base, _ in emps:
            if d.weekday() >= 5:
                status, cin, cout = "WO", None, None
            elif d in HOLIDAYS:
                status, cin, cout = "H", None, None
            else:
                s0 = streaks.get(code)
                r = random.random()
                if s0 and s0[0] <= d < s0[0] + timedelta(days=s0[1]):
                    status = "A"
                elif r > base + (0.02 if d.weekday() == 0 else 0):  # a little worse on Mondays
                    status = "LV" if random.random() < 0.45 else "A"
                else:
                    status = "P"
                cin = cout = None
                if status == "P":
                    late_p = 0.45 if code in chronic else 0.08
                    mins = random.randint(35, 80) if random.random() < late_p else random.randint(-25, 20)
                    t_in = datetime(d.year, d.month, d.day, 9, 30) + timedelta(minutes=mins - 30 + 30)
                    t_in = datetime(d.year, d.month, d.day, 9, 0) + timedelta(minutes=mins + 15)
                    hrs = random.uniform(7.4, 9.2) if random.random() > 0.05 else random.uniform(3.0, 4.5)
                    cin, cout = t_in, t_in + timedelta(hours=hrs)
                    if hrs < 4.5:
                        status = "HD"
            con.execute("INSERT INTO attendance_logs (emp_code, work_date, in_time, out_time, status) VALUES (?,?,?,?,?)",
                        (code, d.isoformat(), cin.isoformat(sep=" ") if cin else None, cout.isoformat(sep=" ") if cout else None, status))
    con.commit(); con.close()
    print(f"{len(emps)} synthetic employees written to {path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo.db")
