"""Standalone question-bank management window."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from data.question_bank import QuestionBank


class RoundDialog(QDialog):
    def __init__(self, parent=None, name="", min_value=200, max_value=1000, value_step=200, dd_count=1):
        super().__init__(parent)
        self.setWindowTitle("Round")
        layout = QFormLayout(self)
        self.name_field = QLineEdit(name)
        self.min_field = self._spin(min_value, 0, 100000)
        self.max_field = self._spin(max_value, 0, 100000)
        self.step_field = self._spin(value_step, 0, 100000)
        self.dd_field = self._spin(dd_count, 0, 20)
        layout.addRow("Round name:", self.name_field)
        layout.addRow("Minimum clue value:", self.min_field)
        layout.addRow("Maximum clue value:", self.max_field)
        layout.addRow("Value step:", self.step_field)
        layout.addRow("Daily Doubles:", self.dd_field)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    @staticmethod
    def _spin(value, minimum, maximum):
        field = QSpinBox()
        field.setRange(minimum, maximum)
        field.setValue(int(value))
        return field

    def values(self):
        return (
            self.name_field.text().strip(),
            self.min_field.value(),
            self.max_field.value(),
            self.step_field.value(),
            self.dd_field.value(),
        )


class CategoryDialog(QDialog):
    def __init__(self, parent=None, name="", description="", is_active=True):
        super().__init__(parent)
        self.setWindowTitle("Category")
        layout = QFormLayout(self)
        self.name_field = QLineEdit(name)
        self.description_field = QPlainTextEdit(description)
        self.description_field.setMaximumHeight(110)
        self.active_field = QCheckBox("Available for game selection")
        self.active_field.setChecked(bool(is_active))
        layout.addRow("Category name:", self.name_field)
        layout.addRow("Description:", self.description_field)
        layout.addRow("", self.active_field)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def values(self):
        return (
            self.name_field.text().strip(),
            self.description_field.toPlainText().strip(),
            self.active_field.isChecked(),
        )


class ImportOptionsDialog(QDialog):
    def __init__(self, bank, records, round_id, category_id, parent=None):
        super().__init__(parent)
        self.bank = bank
        self.records = records
        self.round_id = round_id
        self.category_id = category_id
        self.preview = None
        self.setWindowTitle("Import XLSX Question Bank")
        self.resize(540, 300)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Merge (keep existing questions)", "merge")
        self.mode_combo.addItem("Replace selected scope", "replace")
        self.scope_combo = QComboBox()
        self.scope_combo.addItem("Entire database", "database")
        self.scope_combo.addItem("Selected round", "round")
        self.scope_combo.addItem("Selected category", "category")
        self.scope_combo.model().item(1).setEnabled(round_id is not None)
        self.scope_combo.model().item(2).setEnabled(category_id is not None)
        self.scope_combo.setCurrentIndex(2 if category_id is not None else 1 if round_id is not None else 0)
        form.addRow("Import strategy:", self.mode_combo)
        form.addRow("Destination scope:", self.scope_combo)
        layout.addLayout(form)

        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet(
            "background: #0d1117; border: 1px solid #30363d; border-radius: 6px; padding: 12px;"
        )
        layout.addWidget(self.summary, 1)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Apply | QDialogButtonBox.Cancel)
        self.apply_button = self.buttons.button(QDialogButtonBox.Apply)
        self.apply_button.setText("Apply Import")
        self.apply_button.setEnabled(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.mode_combo.currentIndexChanged.connect(self._update_preview)
        self.scope_combo.currentIndexChanged.connect(self._update_preview)
        self._update_preview()

    def _update_preview(self):
        scope = self.scope_combo.currentData()
        try:
            self.preview = self.bank.preview_import(
                self.records, self.mode_combo.currentData(), scope,
                round_id=self.round_id, category_id=self.category_id,
            )
        except ValueError as ex:
            self.preview = None
            self.apply_button.setEnabled(False)
            self.summary.setText(str(ex))
            return

        preview = self.preview
        mode = self.mode_combo.currentData()
        details = [
            f"Preview: {preview['clue_count']} question(s) in {preview['category_count']} categor(y/ies).",
        ]
        if mode == "merge":
            details.append(
                f"{preview['add_count']} will be added; {preview['duplicate_count']} exact question/answer "
                "match(es) will be skipped."
            )
        else:
            details.append("Only the selected destination scope will be replaced.")
        if scope == "database":
            details.append("All categories/questions will be replaced; round configuration and player records remain.")
        elif scope == "round":
            details.append(f"Only round ID {self.round_id} will be replaced.")
        else:
            details.append("Only the currently selected category will be replaced.")
        self.summary.setText("\n".join(details))
        self.apply_button.setEnabled(True)

    def selected_mode(self):
        return self.mode_combo.currentData()

    def selected_scope(self):
        return self.scope_combo.currentData()


class QuestionDatabaseWindow(QMainWindow):
    """Round/category/question editor that uses the game's existing SQLite database."""

    def __init__(self, db_path=None, parent=None):
        super().__init__(parent)
        self.bank = QuestionBank(db_path)
        self.db_path = str(self.bank.db.db_path)
        self.setWindowTitle("Open-J | Question Database")
        self.resize(1180, 760)
        self.setMinimumSize(780, 520)
        self.setStyleSheet("""
            QMainWindow, QDialog { background: #0d1117; color: #e6edf3; }
            QLabel { color: #e6edf3; }
            QTreeWidget, QTableWidget, QComboBox, QSpinBox {
                background: #0d1117; color: #e6edf3; border: 1px solid #30363d;
                selection-background-color: #1f6feb; padding: 4px;
            }
            QHeaderView::section {
                background: #161b22; color: #c9d1d9; border: 1px solid #30363d;
                padding: 6px; font-weight: bold;
            }
            QPushButton {
                background: #21262d; color: #e6edf3; border: 1px solid #30363d;
                border-radius: 5px; padding: 7px 12px; font-weight: 600;
            }
            QPushButton:hover { background: #30363d; }
        """)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        top = QHBoxLayout()
        title = QLabel("QUESTION DATABASE")
        title.setStyleSheet("font-size: 18px; font-weight: 900; color: #58a6ff;")
        self.db_label = QLabel(Path(self.db_path).name)
        self.db_label.setToolTip(self.db_path)
        self.db_label.setStyleSheet("color: #8b949e;")
        self.import_button = QPushButton("Import XLSX…")
        self.import_button.clicked.connect(self._import_xlsx)
        self.more_button = QPushButton("More Actions ▾")
        self.more_button.clicked.connect(self._show_more_actions)
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self.db_label)
        top.addWidget(self.import_button)
        top.addWidget(self.more_button)
        layout.addLayout(top)

        splitter = QSplitter()
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.setSpacing(8)
        left_layout.addWidget(QLabel("Games / Rounds / Categories"))
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.currentItemChanged.connect(self._selection_changed)
        left_layout.addWidget(self.tree, 1)

        tree_actions = QHBoxLayout()
        self.add_round_button = QPushButton("+ Round")
        self.add_category_button = QPushButton("+ Category")
        self.rename_button = QPushButton("Edit")
        self.delete_button = QPushButton("Delete")
        self.add_round_button.clicked.connect(self._add_round)
        self.add_category_button.clicked.connect(self._add_category)
        self.rename_button.clicked.connect(self._rename_selected)
        self.delete_button.clicked.connect(self._delete_selected)
        for button in (self.add_round_button, self.add_category_button, self.rename_button, self.delete_button):
            tree_actions.addWidget(button)
        left_layout.addLayout(tree_actions)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 0, 0, 0)
        right_layout.setSpacing(8)
        self.scope_label = QLabel("Select a category to browse its questions.")
        self.scope_label.setStyleSheet("font-size: 15px; font-weight: bold; color: #58a6ff;")
        right_layout.addWidget(self.scope_label)
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            ["ID", "Col", "Row", "Points", "Question / Clue", "Answer", "Asset", "DD", "Used"]
        )
        self.table.setColumnHidden(0, True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.setColumnWidth(1, 60)
        self.table.setColumnWidth(2, 60)
        self.table.setColumnWidth(3, 90)
        self.table.setColumnWidth(4, 310)
        self.table.setColumnWidth(5, 270)
        self.table.setColumnWidth(6, 160)
        self.table.setColumnWidth(7, 55)
        right_layout.addWidget(self.table, 1)

        question_actions = QHBoxLayout()
        self.add_question_button = QPushButton("+ Question")
        self.save_button = QPushButton("Save Changes")
        self.save_button.setStyleSheet("background: #238636; color: white;")
        self.add_question_button.clicked.connect(self._add_question)
        self.save_button.clicked.connect(self._save_questions)
        question_actions.addWidget(self.add_question_button)
        question_actions.addStretch()
        question_actions.addWidget(self.save_button)
        right_layout.addLayout(question_actions)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        layout.addWidget(splitter, 1)

        self.status = QLabel("")
        self.status.setStyleSheet("color: #8b949e;")
        layout.addWidget(self.status)
        self._build_actions_menu()
        self._refresh_tree()

    def _build_actions_menu(self):
        self.actions_menu = QMenu(self)
        select_all = QAction("Select All Questions", self)
        select_all.triggered.connect(self.table.selectAll)
        deselect_all = QAction("Deselect All", self)
        deselect_all.triggered.connect(self.table.clearSelection)
        delete_selected = QAction("Delete Selected Questions…", self)
        delete_selected.triggered.connect(self._delete_selected_questions)
        delete_all = QAction("Delete All Questions in Current Scope…", self)
        delete_all.triggered.connect(self._delete_all_in_scope)
        delete_database = QAction("Delete All Questions in Entire Database…", self)
        delete_database.triggered.connect(self._delete_all_database)
        bulk_add = QAction("Bulk Add Questions…", self)
        bulk_add.triggered.connect(self._bulk_add)
        self.actions_menu.addAction(select_all)
        self.actions_menu.addAction(deselect_all)
        self.actions_menu.addSeparator()
        self.actions_menu.addAction(delete_selected)
        self.actions_menu.addAction(delete_all)
        self.actions_menu.addAction(delete_database)
        self.actions_menu.addAction(bulk_add)

    def _show_more_actions(self):
        self.actions_menu.exec(self.more_button.mapToGlobal(self.more_button.rect().bottomLeft()))

    def _refresh_tree(self, selected_round=None, selected_category=None):
        self.tree.blockSignals(True)
        self.tree.clear()
        restore = None
        game_item = QTreeWidgetItem(["Open-J Game"])
        game_item.setData(0, Qt.UserRole, ("game", None))
        self.tree.addTopLevelItem(game_item)
        for round_row in self.bank.get_rounds():
            round_item = QTreeWidgetItem([f"{round_row['round_number']}. {round_row['name']}"])
            round_item.setData(0, Qt.UserRole, ("round", round_row["id"]))
            game_item.addChild(round_item)
            for category in self.bank.get_categories(round_row["id"]):
                category_item = QTreeWidgetItem([category["name"]])
                category_item.setData(0, Qt.UserRole, ("category", category["id"]))
                round_item.addChild(category_item)
                if category["id"] == selected_category:
                    restore = category_item
            if selected_round == round_row["id"] and restore is None:
                restore = round_item
        game_item.setExpanded(True)
        if restore is None:
            restore = game_item
        if restore is not None:
            self.tree.setCurrentItem(restore)
        self.tree.blockSignals(False)
        if restore is not None:
            self._selection_changed(restore, None)
        else:
            self._selection_changed(None, None)

    def _current_scope(self):
        item = self.tree.currentItem()
        if item is None:
            return None, None
        data = item.data(0, Qt.UserRole)
        return data if data else (None, None)

    def _selection_changed(self, current, previous):
        kind, item_id = self._current_scope() if current else (None, None)
        is_category = kind == "category"
        self.add_round_button.setEnabled(kind in ("game", "round"))
        self.add_category_button.setEnabled(kind == "round")
        self.rename_button.setEnabled(kind in ("round", "category"))
        self.delete_button.setEnabled(kind in ("round", "category"))
        self.add_question_button.setEnabled(is_category)
        self.save_button.setEnabled(is_category)
        self.table.setEnabled(is_category)
        self.table.setRowCount(0)
        if kind == "category":
            with self.bank.db.get_connection() as conn:
                row = conn.execute(
                    "SELECT c.name, r.name AS round_name FROM categories c "
                    "JOIN rounds r ON r.id = c.round_id WHERE c.id = ?", (item_id,)
                ).fetchone()
            self.scope_label.setText(f"{row['round_name']}  /  {row['name']}" if row else "Category unavailable")
            for question in self.bank.get_questions(item_id):
                self._append_question_row(question)
            self.status.setText(f"{self.table.rowCount()} question(s) in this category.")
        elif kind == "round":
            self.scope_label.setText(f"{current.text(0)} — select a category to browse questions")
            self.status.setText("Manage categories for this round in the tree.")
        else:
            self.scope_label.setText("Select a category to browse its questions.")
            self.status.setText("")

    def _append_question_row(self, question=None):
        question = question or {}
        row = self.table.rowCount()
        self.table.insertRow(row)
        values = (
            question.get("id", ""), question.get("col_index", 0), question.get("row_index", row),
            question.get("points", 200), question.get("clue_text", ""),
            question.get("answer_text", ""), question.get("asset_filename", ""),
        )
        for column, value in enumerate(values):
            item = QTableWidgetItem(str(value))
            self.table.setItem(row, column, item)
        for column, key in ((7, "is_daily_double"), (8, "is_used")):
            flag_item = QTableWidgetItem()
            flag_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            flag_item.setCheckState(Qt.Checked if question.get(key, 0) else Qt.Unchecked)
            self.table.setItem(row, column, flag_item)

    def _selected_round_id(self):
        kind, item_id = self._current_scope()
        if kind == "round":
            return item_id
        item = self.tree.currentItem()
        if item is not None and item.parent():
            return item.parent().data(0, Qt.UserRole)[1]
        return None

    def _add_round(self):
        kind, _ = self._current_scope()
        if kind not in ("game", "round"):
            return
        dialog = RoundDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        name, min_value, max_value, step, dd_count = dialog.values()
        try:
            round_id = self.bank.add_round(name, min_value, max_value, step, dd_count)
            self._refresh_tree(selected_round=round_id)
        except Exception as ex:
            QMessageBox.critical(self, "Round Error", str(ex))

    def _add_category(self):
        kind, round_id = self._current_scope()
        if kind != "round":
            return
        dialog = CategoryDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            name, description, active = dialog.values()
            category_id = self.bank.add_category(round_id, name)
            if description or not active:
                self.bank.update_category(category_id, name, description, active)
            self._refresh_tree(selected_round=round_id, selected_category=category_id)
        except Exception as ex:
            QMessageBox.critical(self, "Category Error", str(ex))

    def _rename_selected(self):
        kind, item_id = self._current_scope()
        if kind not in ("round", "category"):
            return
        item = self.tree.currentItem()
        try:
            if kind == "round":
                round_info = next(row for row in self.bank.get_rounds() if row["id"] == item_id)
                dialog = RoundDialog(
                    self, round_info["name"], round_info["min_value"], round_info["max_value"],
                    round_info["value_step"], round_info["dd_count"],
                )
                if dialog.exec() != QDialog.Accepted:
                    return
                name, min_value, max_value, step, dd_count = dialog.values()
                self.bank.update_round(item_id, name, min_value, max_value, step, dd_count)
                self._refresh_tree(selected_round=item_id)
            else:
                round_id = self._selected_round_id()
                category = next(row for row in self.bank.get_categories(round_id) if row["id"] == item_id)
                dialog = CategoryDialog(
                    self, category["name"], category["description"], category["is_active"]
                )
                if dialog.exec() != QDialog.Accepted:
                    return
                name, description, active = dialog.values()
                self.bank.update_category(item_id, name, description, active)
                self._refresh_tree(selected_round=round_id, selected_category=item_id)
        except Exception as ex:
            QMessageBox.critical(self, "Rename Error", str(ex))

    def _delete_selected(self):
        kind, item_id = self._current_scope()
        if kind not in ("round", "category"):
            return
        label = "round and all its categories/questions" if kind == "round" else "category and all its questions"
        answer = QMessageBox.question(
            self, "Confirm Delete", f"Delete this {label}? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            if kind == "round":
                self.bank.delete_round(item_id)
            else:
                self.bank.delete_category(item_id)
            self._refresh_tree()
        except Exception as ex:
            QMessageBox.critical(self, "Delete Error", str(ex))

    def _add_question(self):
        kind, _ = self._current_scope()
        if kind == "category":
            self._append_question_row()

    @staticmethod
    def _cell_text(table, row, column):
        item = table.item(row, column)
        return item.text().strip() if item else ""

    def _save_questions(self):
        kind, category_id = self._current_scope()
        if kind != "category":
            return
        try:
            questions = []
            for row in range(self.table.rowCount()):
                clue_text = self._cell_text(self.table, row, 4)
                answer_text = self._cell_text(self.table, row, 5)
                if not clue_text or not answer_text:
                    raise ValueError(f"Question row {row + 1} needs both clue and answer text.")
                id_text = self._cell_text(self.table, row, 0)
                questions.append({
                    "id": int(id_text) if id_text else None,
                    "col_index": self._cell_text(self.table, row, 1) or "0",
                    "row_index": self._cell_text(self.table, row, 2) or str(row),
                    "points": self._cell_text(self.table, row, 3) or "0",
                    "clue_text": clue_text,
                    "answer_text": answer_text,
                    "asset_filename": self._cell_text(self.table, row, 6),
                    "is_daily_double": self.table.item(row, 7).checkState() == Qt.Checked,
                    "is_used": self.table.item(row, 8).checkState() == Qt.Checked,
                })
            self.bank.save_questions(category_id, questions)
            self._refresh_tree(selected_round=self._selected_round_id(), selected_category=category_id)
            self.status.setText("Question changes saved.")
        except Exception as ex:
            QMessageBox.critical(self, "Save Error", str(ex))

    def _delete_selected_questions(self):
        kind, category_id = self._current_scope()
        if kind != "category":
            QMessageBox.information(self, "Select a Category", "Select a category before deleting questions.")
            return
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()}, reverse=True)
        ids = [
            int(self._cell_text(self.table, row, 0))
            for row in rows if self._cell_text(self.table, row, 0)
        ]
        if not rows:
            QMessageBox.information(self, "Select Questions", "Select one or more question rows first.")
            return
        if QMessageBox.question(
            self, "Delete Selected Questions", f"Delete {len(rows)} selected question(s)?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        try:
            if ids:
                self.bank.delete_questions(category_id, ids)
            for row in rows:
                self.table.removeRow(row)
            self.status.setText(f"Deleted {len(rows)} selected question(s).")
        except Exception as ex:
            QMessageBox.critical(self, "Delete Error", str(ex))

    def _delete_all_in_scope(self):
        kind, item_id = self._current_scope()
        if kind is None:
            QMessageBox.information(self, "Select a Scope", "Select a round or category first.")
            return
        if kind == "category":
            scope, details = "category", "all questions in the selected category"
            category_id, round_id = item_id, None
        else:
            scope, details = "round", "all categories and questions in the selected round"
            category_id, round_id = None, item_id
        if QMessageBox.question(
            self, "Delete All in Scope", f"Delete {details}? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        try:
            self.bank.delete_scope(scope, round_id=round_id, category_id=category_id)
            self._refresh_tree(selected_round=round_id, selected_category=category_id)
        except Exception as ex:
            QMessageBox.critical(self, "Delete Error", str(ex))

    def _delete_all_database(self):
        if QMessageBox.question(
            self, "Delete Entire Question Database",
            "Delete every category and question in the database? Round settings, player records, and matches remain. "
            "This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        try:
            self.bank.delete_scope("database")
            self._refresh_tree()
            self.status.setText("All categories and questions were deleted.")
        except Exception as ex:
            QMessageBox.critical(self, "Delete Error", str(ex))

    def _bulk_add(self):
        kind, category_id = self._current_scope()
        if kind != "category":
            QMessageBox.information(self, "Select a Category", "Bulk Add applies only to the selected category.")
            return
        count, accepted = QInputDialog.getInt(
            self, "Bulk Add Questions", "Number of blank question rows to add:", 5, 1, 500
        )
        if not accepted:
            return
        try:
            self.bank.bulk_add_questions(category_id, count)
            self._refresh_tree(selected_round=self._selected_round_id(), selected_category=category_id)
            self.status.setText(f"Added {count} blank question row(s) to this category.")
        except Exception as ex:
            QMessageBox.critical(self, "Bulk Add Error", str(ex))

    def _import_xlsx(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Import Question Bank from Excel", "", "Excel Workbook (*.xlsx)"
        )
        if not file_path:
            return
        try:
            records = self.bank.read_xlsx(file_path)
            kind, item_id = self._current_scope()
            round_id = item_id if kind == "round" else self._selected_round_id()
            category_id = item_id if kind == "category" else None
            dialog = ImportOptionsDialog(self.bank, records, round_id, category_id, self)
            if dialog.exec() != QDialog.Accepted or dialog.preview is None:
                return
            result = self.bank.apply_import(
                dialog.preview, dialog.selected_mode(), dialog.selected_scope(),
                round_id=round_id, category_id=category_id,
            )
            self._refresh_tree(selected_round=round_id, selected_category=category_id)
            self.status.setText(
                f"Import complete: {result['inserted']} added, {result['skipped']} duplicate(s) skipped."
            )
            QMessageBox.information(
                self, "Import Complete",
                f"Added {result['inserted']} question(s); skipped {result['skipped']} duplicate(s).",
            )
        except Exception as ex:
            QMessageBox.critical(self, "XLSX Import Error", str(ex))


def main():
    import sys
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    owns_app = app is None
    if owns_app:
        app = QApplication(sys.argv)
        app.setApplicationName("Open-J Question Database")
    db_path = sys.argv[1] if len(sys.argv) > 1 else None
    window = QuestionDatabaseWindow(db_path)
    window.show()
    if owns_app:
        app.exec()
