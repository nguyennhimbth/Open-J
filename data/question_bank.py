"""Question-bank operations shared by the standalone editor and game application."""

import re
from decimal import Decimal, InvalidOperation
from typing import Dict, Iterable, List, Optional, Tuple

from openpyxl import load_workbook

from data.db import DatabaseManager


class QuestionBank:
    """CRUD and validated XLSX import operations for the shared SQLite question bank."""

    def __init__(self, db_path=None):
        self.db = DatabaseManager(db_path)

    @staticmethod
    def normalize_text(value) -> str:
        return " ".join(str(value or "").split()).casefold()

    def get_rounds(self):
        with self.db.get_connection() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM rounds ORDER BY round_number, id"
            ).fetchall()]

    def get_categories(self, round_id: int):
        with self.db.get_connection() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT id, name, round_id, description, is_active FROM categories "
                "WHERE round_id = ? ORDER BY name COLLATE NOCASE, id",
                (round_id,),
            ).fetchall()]

    def get_questions(self, category_id: int):
        with self.db.get_connection() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM clues WHERE category_id = ? ORDER BY row_index, col_index, id",
                (category_id,),
            ).fetchall()]

    def add_round(self, name: str, min_value=200, max_value=1000, value_step=200, dd_count=1):
        name = name.strip()
        if not name:
            raise ValueError("Round name cannot be blank.")
        if min_value < 0 or max_value < min_value or value_step < 0 or dd_count < 0:
            raise ValueError("Round values must be non-negative and the maximum cannot be below the minimum.")
        with self.db.get_connection() as conn:
            if any(self.normalize_text(row["name"]) == self.normalize_text(name) for row in conn.execute(
                "SELECT name FROM rounds"
            )):
                raise ValueError("A round with this name already exists.")
            round_number = conn.execute(
                "SELECT COALESCE(MAX(round_number), 0) + 1 FROM rounds"
            ).fetchone()[0]
            cursor = conn.execute(
                "INSERT INTO rounds (name, round_number, min_value, max_value, value_step, dd_count) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (name, round_number, min_value, max_value, value_step, dd_count),
            )
            return cursor.lastrowid

    def update_round(self, round_id: int, name: str, min_value: int, max_value: int, value_step: int, dd_count: int):
        name = name.strip()
        if not name:
            raise ValueError("Round name cannot be blank.")
        if min_value < 0 or max_value < min_value or value_step < 0 or dd_count < 0:
            raise ValueError("Round values must be non-negative and the maximum cannot be below the minimum.")
        with self.db.get_connection() as conn:
            if any(
                row["id"] != round_id and self.normalize_text(row["name"]) == self.normalize_text(name)
                for row in conn.execute("SELECT id, name FROM rounds")
            ):
                raise ValueError("A round with this name already exists.")
            conn.execute(
                "UPDATE rounds SET name=?, min_value=?, max_value=?, value_step=?, dd_count=? WHERE id=?",
                (name, min_value, max_value, value_step, dd_count, round_id),
            )

    def delete_round(self, round_id: int):
        with self.db.get_connection() as conn:
            conn.execute("DELETE FROM rounds WHERE id = ?", (round_id,))

    def add_category(self, round_id: int, name: str):
        name = name.strip()
        if not name:
            raise ValueError("Category name cannot be blank.")
        with self.db.get_connection() as conn:
            if any(self.normalize_text(row["name"]) == self.normalize_text(name) for row in conn.execute(
                "SELECT name FROM categories WHERE round_id = ?", (round_id,)
            )):
                raise ValueError("A category with this name already exists in the selected round.")
            cursor = conn.execute(
                "INSERT INTO categories (name, round_id, description, is_active) VALUES (?, ?, '', 1)",
                (name, round_id),
            )
            return cursor.lastrowid

    def update_category(self, category_id: int, name: str, description: str, is_active: bool):
        name = name.strip()
        if not name:
            raise ValueError("Category name cannot be blank.")
        with self.db.get_connection() as conn:
            current = conn.execute(
                "SELECT round_id FROM categories WHERE id = ?", (category_id,)
            ).fetchone()
            if not current:
                raise ValueError("The selected category no longer exists.")
            if any(
                self.normalize_text(row["name"]) == self.normalize_text(name)
                for row in conn.execute(
                    "SELECT name FROM categories WHERE round_id = ? AND id != ?",
                    (current["round_id"], category_id),
                )
            ):
                raise ValueError("A category with this name already exists in the selected round.")
            conn.execute(
                "UPDATE categories SET name=?, description=?, is_active=? WHERE id=?",
                (name, description.strip(), int(is_active), category_id),
            )

    def delete_category(self, category_id: int):
        with self.db.get_connection() as conn:
            conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))

    @staticmethod
    def _xlsx_header(value):
        return re.sub(r"[^a-z0-9]", "", str(value or "").strip().lower())

    @staticmethod
    def _xlsx_integer(value, field_name: str, row_number: int, default=None):
        if value is None or str(value).strip() == "":
            if default is not None:
                return default
            raise ValueError(f"Row {row_number}: {field_name} is required.")
        try:
            number = Decimal(str(value).strip().replace(",", "").replace("$", ""))
            if not number.is_finite() or number != number.to_integral_value():
                raise ValueError
            return int(number)
        except (InvalidOperation, ValueError):
            raise ValueError(f"Row {row_number}: {field_name} must be a whole number.")

    @staticmethod
    def _xlsx_round(value, row_number: int):
        text = str(value or "").strip().lower()
        if "final" in text:
            return 3
        if "tie" in text:
            return 4
        match = re.search(r"(?:^|\bround\s*)(\d+)(?=\s|$|\()", text)
        if match:
            round_id = int(match.group(1))
            if round_id < 1:
                raise ValueError(f"Row {row_number}: Round must be a positive round number.")
            return round_id
        try:
            round_id = QuestionBank._xlsx_integer(text, "Round", row_number)
        except ValueError:
            raise ValueError(f"Row {row_number}: Round must be a positive round number.")
        if round_id < 1:
            raise ValueError(f"Row {row_number}: Round must be a positive round number.")
        return round_id

    @staticmethod
    def _xlsx_bool(value, field_name: str, row_number: int):
        if value is None or str(value).strip() == "":
            return 0
        if isinstance(value, bool):
            return int(value)
        text = str(value).strip().lower()
        if text in ("1", "true", "yes", "y"):
            return 1
        if text in ("0", "false", "no", "n"):
            return 0
        raise ValueError(f"Row {row_number}: {field_name} must be Yes/No or True/False.")

    def read_xlsx(self, file_path: str) -> List[dict]:
        workbook = load_workbook(file_path, read_only=True, data_only=True)
        try:
            rows = workbook.active.iter_rows(values_only=True)
            headers = next(rows, None)
            if not headers:
                raise ValueError("The selected workbook is empty.")

            aliases = {
                "round": "round", "roundid": "round", "roundnumber": "round",
                "category": "category", "categoryname": "category", "topic": "category", "topicname": "category",
                "points": "points", "value": "points", "cluevalue": "points",
                "question": "question", "questiontext": "question", "clue": "question", "cluetext": "question",
                "answer": "answer", "answertext": "answer", "response": "answer",
                "col": "col", "column": "col", "colindex": "col", "columnindex": "col",
                "row": "row", "rowindex": "row",
                "asset": "asset", "assetfile": "asset", "assetfilename": "asset",
                "dailydouble": "daily_double", "isdailydouble": "daily_double", "isdd": "daily_double",
                "isused": "is_used",
            }
            columns = {}
            for index, header in enumerate(headers):
                field = aliases.get(self._xlsx_header(header))
                if field and field not in columns:
                    columns[field] = index

            required = {"round", "category", "points", "question", "answer"}
            missing = sorted(required - columns.keys())
            if missing:
                raise ValueError(
                    "Missing required column(s): " + ", ".join(missing)
                    + ". Required headers: Round, Category, Points, Question, Answer."
                )

            records = []
            category_order: Dict[Tuple[int, str], int] = {}
            next_category_index: Dict[int, int] = {}
            clue_counts: Dict[Tuple[int, str], int] = {}
            positions = set()
            for row_number, row in enumerate(rows, start=2):
                if not row or not any(value is not None and str(value).strip() for value in row):
                    continue

                def cell(field, default=None):
                    index = columns.get(field)
                    return row[index] if index is not None and index < len(row) else default

                round_id = self._xlsx_round(cell("round"), row_number)
                category = str(cell("category") or "").strip()
                question = str(cell("question") or "").strip()
                answer = str(cell("answer") or "").strip()
                if not category or not question or not answer:
                    raise ValueError(f"Row {row_number}: Category, Question, and Answer cannot be blank.")
                points = self._xlsx_integer(cell("points"), "Points", row_number)
                col_value = cell("col")
                row_value = cell("row")
                col = None if col_value is None or str(col_value).strip() == "" else self._xlsx_integer(
                    col_value, "Col", row_number
                )
                row_index = None if row_value is None or str(row_value).strip() == "" else self._xlsx_integer(
                    row_value, "Row", row_number
                )
                key = (round_id, self.normalize_text(category))
                if key not in category_order:
                    category_order[key] = next_category_index.get(round_id, 0)
                    next_category_index[round_id] = category_order[key] + 1
                clue_index = clue_counts.get(key, 0)
                clue_counts[key] = clue_index + 1
                col_index = category_order[key] if col is None else col
                resolved_row = clue_index if row_index is None else row_index
                position = (round_id, col_index, resolved_row)
                if position in positions:
                    raise ValueError(
                        f"Row {row_number}: duplicate board position in round {round_id}, category '{category}'."
                    )
                positions.add(position)
                records.append({
                    "round_id": round_id,
                    "category": category,
                    "category_key": key[1],
                    "category_index": category_order[key],
                    "col_index": col_index,
                    "row_index": resolved_row,
                    "points": points,
                    "question": question,
                    "answer": answer,
                    "asset": str(cell("asset") or "").strip(),
                    "is_daily_double": self._xlsx_bool(cell("daily_double"), "Daily Double", row_number),
                    "is_used": self._xlsx_bool(cell("is_used"), "Is Used", row_number),
                })
            if not records:
                raise ValueError("The selected workbook has no question rows.")
            if any(record["points"] < 0 or record["col_index"] < 0 or record["row_index"] < 0 for record in records):
                raise ValueError("Points, Col, and Row cannot be negative.")
            return records
        finally:
            workbook.close()

    def _filter_import_scope(self, records: Iterable[dict], scope: str, round_id=None, category_id=None):
        selected = list(records)
        category_name = None
        if scope == "round":
            selected = [record for record in selected if record["round_id"] == round_id]
        elif scope == "category":
            with self.db.get_connection() as conn:
                row = conn.execute(
                    "SELECT round_id, name FROM categories WHERE id = ?", (category_id,)
                ).fetchone()
            if not row:
                raise ValueError("The selected destination category no longer exists.")
            selected = [
                record for record in selected
                if record["round_id"] == row["round_id"]
                and self.normalize_text(record["category"]) == self.normalize_text(row["name"])
            ]
            category_name = row["name"]
        if not selected:
            raise ValueError("The workbook contains no questions within the selected destination scope.")
        return selected, category_name

    def preview_import(self, records: Iterable[dict], mode: str, scope: str, round_id=None, category_id=None):
        if mode not in ("replace", "merge"):
            raise ValueError("Import mode must be Replace or Merge.")
        selected, _ = self._filter_import_scope(records, scope, round_id, category_id)
        category_keys = {(r["round_id"], r["category_key"]) for r in selected}
        duplicates = 0
        with self.db.get_connection() as conn:
            known_rounds = {row["id"] for row in conn.execute("SELECT id FROM rounds")}
            missing_rounds = sorted({r["round_id"] for r in selected} - known_rounds)
            if missing_rounds:
                raise ValueError(
                    "Create these round(s) before importing: " + ", ".join(map(str, missing_rounds))
                )
        if mode == "merge":
            with self.db.get_connection() as conn:
                matches = {
                    (
                        row["round_id"], self.normalize_text(row["category_name"]),
                        self.normalize_text(row["clue_text"]), self.normalize_text(row["answer_text"]),
                    )
                    for row in conn.execute(
                        "SELECT c.round_id, c.name AS category_name, cl.clue_text, cl.answer_text "
                        "FROM clues cl JOIN categories c ON c.id = cl.category_id"
                    )
                }
                for record in selected:
                    key = (
                        record["round_id"], record["category_key"],
                        self.normalize_text(record["question"]), self.normalize_text(record["answer"]),
                    )
                    if key in matches:
                        duplicates += 1
                    else:
                        matches.add(key)
        return {
            "records": selected,
            "clue_count": len(selected),
            "category_count": len(category_keys),
            "duplicate_count": duplicates,
            "add_count": len(selected) - duplicates,
        }

    def apply_import(self, preview: dict, mode: str, scope: str, round_id=None, category_id=None):
        records = preview["records"]
        if mode not in ("replace", "merge"):
            raise ValueError("Import mode must be Replace or Merge.")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if mode == "replace":
                if scope == "database":
                    cursor.execute("DELETE FROM clues")
                    cursor.execute("DELETE FROM categories")
                elif scope == "round":
                    cursor.execute("DELETE FROM categories WHERE round_id = ?", (round_id,))
                elif scope == "category":
                    cursor.execute("DELETE FROM clues WHERE category_id = ?", (category_id,))
                else:
                    raise ValueError("Unknown replacement scope.")

            known_rounds = {row["id"] for row in cursor.execute("SELECT id FROM rounds")}
            missing_rounds = sorted({r["round_id"] for r in records} - known_rounds)
            if missing_rounds:
                raise ValueError(
                    "Create these round(s) before importing: " + ", ".join(map(str, missing_rounds))
                )

            categories_by_name = {
                (row["round_id"], self.normalize_text(row["name"])): row["id"]
                for row in cursor.execute("SELECT id, round_id, name FROM categories")
            }
            existing_matches = {
                (
                    row["category_id"], self.normalize_text(row["clue_text"]),
                    self.normalize_text(row["answer_text"]),
                )
                for row in cursor.execute("SELECT category_id, clue_text, answer_text FROM clues")
            }
            category_ids = {}
            inserted = 0
            skipped = 0
            for record in records:
                group_key = (record["round_id"], record["category_key"])
                if scope == "category":
                    cat_id = category_id
                elif group_key in category_ids:
                    cat_id = category_ids[group_key]
                else:
                    cat_id = categories_by_name.get(group_key)
                    if cat_id is None:
                        cursor.execute(
                            "INSERT INTO categories (name, round_id, description, is_active) VALUES (?, ?, '', 1)",
                            (record["category"], record["round_id"]),
                        )
                        cat_id = cursor.lastrowid
                        categories_by_name[group_key] = cat_id
                    category_ids[group_key] = cat_id

                match_key = (
                    cat_id, self.normalize_text(record["question"]), self.normalize_text(record["answer"])
                )
                if mode == "merge" and match_key in existing_matches:
                    skipped += 1
                    continue

                cursor.execute("""
                    INSERT INTO clues (
                        category_id, round_id, col_index, row_index, points, clue_text,
                        answer_text, asset_filename, is_daily_double, is_used, is_ongame, is_tiebreaker
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """, (
                    cat_id, record["round_id"], record["col_index"], record["row_index"],
                    record["points"], record["question"], record["answer"], record["asset"],
                    record["is_daily_double"], record["is_used"], int(record["round_id"] == 4),
                ))
                existing_matches.add(match_key)
                inserted += 1
        return {"inserted": inserted, "skipped": skipped}

    def save_question(self, category_id: int, clue: dict):
        self.save_questions(category_id, [clue])

    def save_questions(self, category_id: int, clues: Iterable[dict]):
        with self.db.get_connection() as conn:
            category = conn.execute(
                "SELECT round_id FROM categories WHERE id = ?", (category_id,)
            ).fetchone()
            if not category:
                raise ValueError("The selected category no longer exists.")
            for clue in clues:
                clue_text = str(clue["clue_text"]).strip()
                answer_text = str(clue["answer_text"]).strip()
                if not clue_text or not answer_text:
                    raise ValueError("Question and answer text cannot be blank.")
                values = (
                    category_id, category["round_id"], int(clue["col_index"]), int(clue["row_index"]),
                    int(clue["points"]), clue_text, answer_text,
                    str(clue.get("asset_filename", "")), int(bool(clue.get("is_daily_double"))),
                    int(bool(clue.get("is_used"))),
                )
                if clue.get("id") is None:
                    conn.execute(
                        "INSERT INTO clues (category_id, round_id, col_index, row_index, points, clue_text, "
                        "answer_text, asset_filename, is_daily_double, is_used, is_ongame, is_tiebreaker) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
                        values + (int(category["round_id"] == 4),),
                    )
                else:
                    cursor = conn.execute(
                        "UPDATE clues SET category_id=?, round_id=?, col_index=?, row_index=?, points=?, "
                        "clue_text=?, answer_text=?, asset_filename=?, is_daily_double=?, is_used=? "
                        "WHERE id=? AND category_id=?",
                        values + (clue["id"], category_id),
                    )
                    if cursor.rowcount == 0:
                        raise ValueError("A question was removed or moved while you were editing.")

    def delete_questions(self, category_id: int, clue_ids: Optional[Iterable[int]] = None):
        with self.db.get_connection() as conn:
            if clue_ids is None:
                conn.execute("DELETE FROM clues WHERE category_id = ?", (category_id,))
                return
            ids = [int(clue_id) for clue_id in clue_ids]
            if not ids:
                return
            placeholders = ",".join("?" for _ in ids)
            conn.execute(
                f"DELETE FROM clues WHERE category_id = ? AND id IN ({placeholders})",
                [category_id, *ids],
            )

    def delete_scope(self, scope: str, round_id=None, category_id=None):
        with self.db.get_connection() as conn:
            if scope == "category":
                conn.execute("DELETE FROM clues WHERE category_id = ?", (category_id,))
            elif scope == "round":
                conn.execute("DELETE FROM categories WHERE round_id = ?", (round_id,))
            elif scope == "database":
                conn.execute("DELETE FROM categories")
                conn.execute(
                    "INSERT INTO app_settings (key, value) VALUES ('disable_default_seed', '1') "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
                )
            else:
                raise ValueError("Unknown delete scope.")

    def bulk_add_questions(self, category_id: int, count: int):
        if count < 1 or count > 500:
            raise ValueError("Bulk add count must be between 1 and 500.")
        with self.db.get_connection() as conn:
            category = conn.execute(
                "SELECT round_id FROM categories WHERE id = ?", (category_id,)
            ).fetchone()
            if not category:
                raise ValueError("The selected category no longer exists.")
            base = 200 if category["round_id"] == 1 else 400 if category["round_id"] == 2 else 0
            cursor = conn.cursor()
            for index in range(count):
                cursor.execute(
                    "INSERT INTO clues (category_id, round_id, col_index, row_index, points, clue_text, "
                    "answer_text, asset_filename, is_daily_double, is_used, is_ongame, is_tiebreaker) "
                    "VALUES (?, ?, 0, ?, ?, '', '', '', 0, 0, 0, ?)",
                    (category_id, category["round_id"], index, base * (index + 1), int(category["round_id"] == 4)),
                )
