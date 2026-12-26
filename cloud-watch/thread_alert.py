"""In-memory outbox. State and notices commit in one transaction."""
from pathlib import Path
ROOT=Path(__file__).resolve().parent
class Busy(Exception):pass
def probe(*,delivery):
    return None
outbox=[]
def send(issues):
    outbox.append(dict(issues))
