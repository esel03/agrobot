"""70 локальных проверок этапа 30 на одной временной базе SQLite в памяти.

Запуск из code с помощью .venv/bin/python -I -B .agro/support/linux/real_read30.py.
Проверяются выбор и совместимость справок БЗ. Обращений к внешним источникам нет.
"""
from collections import Counter
from contextlib import closing
from itertools import permutations, product
from pathlib import Path
import sqlite3
import sys


ROOT = Path(__file__).resolve().parents[3]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
from agrobot.knowledge import KnowledgeStore
from agrobot.read_references import compatible, knowledge_reference


def main():
    if not __debug__:
        raise RuntimeError("Запустите без оптимизации Python")
    for name in ("knowledge", "read_references", "reference_facts", "phones", "storage"):
        module = sys.modules["agrobot." + name]
        if Path(module.__file__).resolve() != ROOT / "agrobot" / (name + ".py"):
            raise RuntimeError("Загружен посторонний модуль")

    checks = Counter()
    months = ("май", "июнь")
    currencies = ("EUR", "USD")
    orders = list(permutations((0, 1)))
    with closing(KnowledgeStore(":memory:")) as kb:
        version = 0

        def select(query, code, period="июнь", price=15000, unit="руб/т", stock=None):
            nonlocal version
            header = "resource,period,price,unit" + (",stock" if stock is not None else "")
            row = f"{code},{period},{price},{unit}" + (f",{stock}" if stock is not None else "")
            version = kb.publish("campaign", "C1", version, [
                dict(id="price", content=header + "\n" + row, format="csv", commercial=True)])
            hits = kb.search(code, manager_id="M1", manager_version=1, campaign_id="C1",
                             campaign_version=version, commercial=True, source_id="price")
            assert len(hits) == 1 and hits[0]["fragment"] == row
            try:
                ref, text = knowledge_reference(hits, query, True, code)
            except ValueError as err:
                if str(err) == "missing or ambiguous evidence":
                    return None
                raise
            assert text == row and ref["resource"] == code and ref["version"] == version
            return ref

        for other, prefix, order in product(("XYZ", "ABCD"), (False, True), orders):
            codes = ("ABC", other)
            q = "Сравните цену " + " и ".join(
                f"за {months[i]} для артикула {codes[i]}" if prefix else
                f"артикула {codes[i]} за {months[i]}" for i in order)
            for i in order:
                assert select(q, codes[i], months[i])
                assert select(q, codes[i], months[1-i]) is None
                checks["R-038 · буквенные артикулы"] += 2

        for order in orders:
            codes = ("K-7", "K-8")
            q = "Сравните цену " + " и ".join(
                f"за {months[i]} и в {currencies[i]} для {codes[i]}" for i in order)
            for i in order:
                assert select(q, codes[i], months[i], unit=currencies[i] + "/т")
                assert select(q, codes[i], months[1-i], unit=currencies[i] + "/т") is None
                assert select(q, codes[i], months[i], unit=currencies[1-i] + "/т") is None
                checks["R-038 · период и валюта"] += 3

        for stock, actual, sku in (
                (0, 0, "K-7"), (5, 5, "K-7"), (None, 5, "K-7"),
                (0, 5, "K-8"), (0, 5, "K-7"), (5, 0, "K-7")):
            a = select("Какая цена K-7 за июнь?", "K-7", stock=stock)
            b = select(f"Какая цена {sku} за июнь?", sku, stock=actual)
            assert a.get("stock") == (str(stock) if stock is not None else None)
            for left, right in ((a, b), (b, a)):
                assert compatible(left, [right]) == (stock is None or stock == actual or sku != "K-7")
                checks["R-095 · остаток CSV"] += 1

        for unit, second, price, explicit, conflict in (
                ("руб/т", "руб/т", 13500, False, True),
                ("руб / т", "руб/т", 13500, False, True),
                ("руб/т", "руб / т", 13500, False, True),
                ("руб / т", "руб/кг", 13500, False, False),
                ("руб / т", "руб/т", 15000, False, False),
                ("руб / т", "руб/т", 15000, True, False),
                ("руб/т", "руб / т", 15000, True, False)):
            q = "Какая цена K-7 за июнь" + (" за т?" if explicit else "?")
            a = select(q, "K-7", unit=unit)
            b = select(q, "K-7", unit=second, price=price)
            assert a and b
            for left, right in ((a, b), (b, a)):
                assert compatible(left, [right]) != conflict
                checks["R-095 · тариф"] += 1

    assert tuple(checks.values()) == (32, 12, 12, 14) and version == 70
    print(f"Этап 30 · Python {sys.version.split()[0]} · SQLite {sqlite3.sqlite_version} в памяти")
    print(f"Проверено версий CSV — {version}")
    for group, count in checks.items():
        print(f"{group} — {count} из {count}")
    print(f"Итого пройдено {sum(checks.values())} из 70 локальных проверок.")
    print("Обе справки получены из локальной базы знаний. REST, голосовой тракт и отмена не проверялись.")


if __name__ == "__main__":
    main()
