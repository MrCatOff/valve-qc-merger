"""Small dialogs: new project, project settings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from valve_qc_merger.project import Settings
from valve_qc_merger.studio import dialog_kit as kit
from valve_qc_merger.studio.icons import icon


def _path_row(edit: QLineEdit, pick) -> QWidget:  # noqa: ANN001 - callable
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(edit, 1)
    button = QToolButton()
    button.setIcon(icon("folder-open"))
    button.setToolTip("Browse…")
    button.setIconSize(QSize(16, 16))
    button.clicked.connect(pick)
    layout.addWidget(button)
    return row


class NewProjectDialog(QDialog):
    """Name + parent folder; the project lands in <folder>/<name>."""

    def __init__(self, parent: QWidget | None = None, folder: Path | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("New project")
        self.name_edit = QLineEdit("MyPack")
        self.folder_edit = QLineEdit(str(folder or Path.home()))
        layout = kit.dialog_layout(self)
        layout.addWidget(kit.header("New project", "One folder holds a pack's models, "
                                    "builds and settings."))
        from valve_qc_merger.project.workflow import TEMPLATES
        self.template_box = QComboBox()
        for key, (title, _what) in TEMPLATES.items():
            self.template_box.addItem(title, key)
        self.template_hint = kit.hint(TEMPLATES["empty"][1])
        self.template_box.currentIndexChanged.connect(
            lambda _i: self.template_hint.setText(TEMPLATES[self.template()][1]))
        form = kit.form()
        form.addRow("Name", self.name_edit)
        form.addRow("Location", _path_row(self.folder_edit, self._pick))
        form.addRow("Start from", self.template_box)
        form.addRow("", self.template_hint)
        layout.addLayout(form)
        self.where = kit.hint("")
        layout.addWidget(self.where)
        for edit in (self.name_edit, self.folder_edit):
            edit.textChanged.connect(self._preview)
        self._preview()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Create")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addSpacing(6)
        layout.addWidget(buttons)
        self.resize(540, self.sizeHint().height())

    def _preview(self) -> None:
        root, _name = self.target()
        self.where.setText(f"Creates {root}" + ("  (already exists)" if root.exists() else ""))

    def _pick(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Location", self.folder_edit.text())
        if folder:
            self.folder_edit.setText(folder)

    def template(self) -> str:
        return self.template_box.currentData()

    def target(self) -> tuple[Path, str]:
        name = self.name_edit.text().strip() or "MyPack"
        return Path(self.folder_edit.text()) / name, name


class ImportServerDialog(QDialog):
    """Project ▸ Import server folder: models, sounds, weapon HUDs at once."""

    def __init__(self, folder: str, categories: list[str],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import server folder")
        layout = kit.dialog_layout(self)
        layout.addWidget(kit.header(
            "Import server folder", "Bring a mod folder (…/cstrike) in at once: its models, "
            "the sounds they play and its weapon HUDs. Models already in the project are "
            "skipped."))
        self.folder_edit = QLineEdit(folder)
        self.folder_edit.setPlaceholderText("…/cstrike")
        self.models_box = QCheckBox("Models (models/, every .mdl — decompiled in the app)")
        self.models_box.setChecked(True)
        self.sounds_box = QComboBox()
        self.sounds_box.addItem("Sounds the imported models play", "used")
        self.sounds_box.addItem("Every sound of sound/ (thousands on a stock server)", "all")
        self.sounds_box.addItem("No sounds", "none")
        self.sprites_box = QCheckBox("Weapon HUDs (sprites/weapon_*.txt and their sheets)")
        self.sprites_box.setChecked(True)
        self.category_box = QComboBox()
        self.category_box.addItem("Uncategorized", None)
        for category in categories:
            self.category_box.addItem(category, category)
        form = kit.form()
        form.addRow("Mod folder", _path_row(self.folder_edit, self._pick))
        form.addRow("", self.models_box)
        form.addRow("Sounds", self.sounds_box)
        form.addRow("", self.sprites_box)
        form.addRow("Models into", self.category_box)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Import")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addSpacing(6)
        layout.addWidget(buttons)
        self.resize(600, self.sizeHint().height())

    def _pick(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Mod folder", self.folder_edit.text())
        if folder:
            self.folder_edit.setText(folder)


class HandsEditor(QWidget):
    """The project's hands (Settings ▸ Hands): each a name and the skin of
    our hand it wears; the retarget puts them all in the "hands" bodygroup.
    No row: one hand, our default skin."""

    def __init__(self, variants: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[tuple[QWidget, QLineEdit, QLineEdit]] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._list = QVBoxLayout()
        layout.addLayout(self._list)
        buttons = QHBoxLayout()
        add_male = QPushButton(icon("hand"), "Add male hand")
        add_male.clicked.connect(lambda: self.add_row("male", ""))
        add_female = QPushButton(icon("hand"), "Add female hand")
        add_female.clicked.connect(lambda: self.add_row("female", ""))
        buttons.addWidget(add_male)
        buttons.addWidget(add_female)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        from valve_qc_merger.handswap.variants import parse
        for spec in variants:
            try:
                name, texture = parse(spec)
            except ValueError:
                name, _sep, texture = spec.partition(":")
            self.add_row(name, spec.partition(":")[2] and texture)

    def add_row(self, name: str, texture: str) -> None:
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        thumb = QLabel()
        thumb.setFixedSize(40, 40)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_edit = QLineEdit(name)
        name_edit.setFixedWidth(90)
        name_edit.setToolTip("Its name: male, female, … (letters, digits, _)")
        texture_edit = QLineEdit(texture)
        from valve_qc_merger.handswap.variants import DEFAULT_TEXTURES
        texture_edit.setPlaceholderText(
            "default skin" if name in DEFAULT_TEXTURES else "skin of our hand (.bmp)")
        texture_edit.textChanged.connect(lambda _t: self._preview(thumb, name_edit, texture_edit))
        name_edit.textChanged.connect(lambda _t: self._preview(thumb, name_edit, texture_edit))
        remove = QToolButton()
        remove.setIcon(icon("trash-2"))
        remove.setToolTip("Remove this hand")
        remove.clicked.connect(lambda: self._remove(row))
        line.addWidget(thumb)
        line.addWidget(name_edit)
        line.addWidget(_path_row(texture_edit, lambda: self._pick(texture_edit)), 1)
        line.addWidget(remove)
        self._list.addWidget(row)
        self._rows.append((row, name_edit, texture_edit))
        self._preview(thumb, name_edit, texture_edit)

    def _remove(self, row: QWidget) -> None:
        self._rows = [r for r in self._rows if r[0] is not row]
        row.setParent(None)
        row.deleteLater()

    def _pick(self, edit: QLineEdit) -> None:
        from valve_qc_merger.resources import resource_path
        start = edit.text() or str(resource_path(Path("storage/hands/textures")))
        path, _ = QFileDialog.getOpenFileName(self, "Skin of our hand", start, "BMP (*.bmp)")
        if path:
            edit.setText(_portable(path))

    def _preview(self, thumb: QLabel, name_edit: QLineEdit, texture_edit: QLineEdit) -> None:
        from valve_qc_merger.handswap.variants import DEFAULT_TEXTURES
        from valve_qc_merger.resources import resource_path
        text = texture_edit.text().strip()
        path = (resource_path(Path(text)) if text
                else Path(DEFAULT_TEXTURES.get(name_edit.text().strip().lower(), "")))
        pixmap = QPixmap(str(path)) if text or path.name else QPixmap()
        thumb.setPixmap(pixmap.scaled(40, 40, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
                        if not pixmap.isNull() else QPixmap())
        thumb.setText("" if not pixmap.isNull() else "?")

    def variants(self) -> list[str]:
        """``name[:skin]`` per row (a row without a name is left out)."""
        out = []
        for _row, name_edit, texture_edit in self._rows:
            name = name_edit.text().strip().lower()
            if not name:
                continue
            texture = texture_edit.text().strip()
            out.append(f"{name}:{texture}" if texture else name)
        return out

    def problems(self) -> list[str]:
        from valve_qc_merger.handswap.variants import parse
        from valve_qc_merger.resources import resource_path
        found = []
        for spec in self.variants():
            try:
                _name, texture = parse(spec)
            except ValueError as exc:
                found.append(str(exc))
                continue
            if not resource_path(Path(texture)).is_file():
                found.append(f"{spec}: skin not found")
        return found


def _portable(path: str) -> str:
    """A path under the program's folder (storage/hands/textures/...) is kept
    relative to it, so the project works on another computer and in the exe."""
    from valve_qc_merger.resources import resource_path
    root = resource_path(Path("."))
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path


class SettingsDialog(QDialog):
    """Project tools: studiomdl (compile), HLAM (preview), the game (deploy)."""

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Project settings")
        self.studiomdl_edit = QLineEdit(settings.studiomdl or "")
        self.studiomdl_edit.setPlaceholderText("path to studiomdl(.exe)")
        self.hlam_edit = QLineEdit(settings.hlam or "")
        self.hlam_edit.setPlaceholderText("HLAM / HLMV (optional)")
        self.game_edit = QLineEdit(settings.game_dir or "")
        self.game_edit.setPlaceholderText("e.g. …/Half-Life/cstrike")
        self.install_edit = QLineEdit(settings.game_install or "")
        self.install_edit.setPlaceholderText("a clean game: …/Half-Life/cstrike (read only)")
        self.folder_edit = QLineEdit(settings.server_folder or "")
        self.folder_edit.setPlaceholderText("e.g. shadowproject (none: models/, sound/)")
        self.deploy_box = QCheckBox("Deploy to the game after every successful compile")
        self.deploy_box.setChecked(settings.deploy_after_compile)
        from valve_qc_merger.workers import default_workers
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(0, 64)
        self.workers_spin.setSpecialValueText(f"Auto ({default_workers()})")
        self.workers_spin.setValue(settings.workers)
        self.workers_spin.setToolTip(
            "Processes that retarget, decompile, normalise and compile models at once. "
            "Auto: this computer's cores minus one.")
        layout = kit.dialog_layout(self)
        layout.addWidget(kit.header("Project settings", "The tools this project uses and "
                                    "where its models go in the game."))
        layout.addWidget(kit.section("Tools"))
        tools = kit.form()
        tools.addRow("studiomdl", _path_row(self.studiomdl_edit,
                                            lambda: self._pick(self.studiomdl_edit)))
        tools.addRow("Model viewer", _path_row(self.hlam_edit,
                                               lambda: self._pick(self.hlam_edit)))
        tools.addRow("Workers", self.workers_spin)
        layout.addLayout(tools)
        layout.addWidget(kit.hint("studiomdl compiles builds (Compile, Run and compile); "
                                  "the model viewer opens compiled models."))
        layout.addWidget(kit.section("Hands"))
        self.hands_editor = HandsEditor(settings.hand_variants)
        layout.addWidget(self.hands_editor)
        layout.addWidget(kit.hint(
            "The hands the retarget puts on every weapon, all in its \"hands\" bodygroup: "
            "a merge with shared hands offers them as one choice (pev_body). Each is our "
            "hand in a skin — male and female skins of storage/hands/textures alike. "
            "None listed: one hand, the default skin. Changing them retargets the "
            "weapons again on the next build."))
        layout.addWidget(kit.section("Game"))
        game = kit.form()
        game.addRow("Game folder", _path_row(self.game_edit, self._pick_game))
        layout.addLayout(game)
        layout.addWidget(self.deploy_box)
        layout.addWidget(kit.hint("Deploy copies compiled models and their manifest into "
                                  "this mod folder (each build can pick a subfolder)."))
        install = kit.form()
        install.addRow("Server folder", self.folder_edit)
        install.addRow("Game install", _path_row(self.install_edit, self._pick_install))
        layout.addLayout(install)
        layout.addWidget(kit.hint(
            "Server folder: the builds put their models in models/<folder>/ and the sounds "
            "they ship in sound/<folder>/ (the game's own sounds stay where they are). "
            "Game install: what every player already has — only read, never changed. "
            "Its sounds (and Half-Life's in valve/ next to it) are offered in Find "
            "similar sounds instead of your copies, and a server package does not ship "
            "them."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addSpacing(6)
        layout.addWidget(buttons)
        self.resize(580, self.sizeHint().height())

    def _accept(self) -> None:
        problems = self.hands_editor.problems()
        if problems:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "Hands", "\n".join(problems))
            return
        self.accept()

    def _pick(self, edit: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose program", edit.text())
        if path:
            edit.setText(path)

    def _pick_game(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Game (mod) folder",
                                                  self.game_edit.text())
        if folder:
            self.game_edit.setText(folder)

    def _pick_install(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Game install (cstrike)",
                                                  self.install_edit.text())
        if folder:
            self.install_edit.setText(folder)

    def apply_to(self, settings: Settings) -> None:
        settings.studiomdl = self.studiomdl_edit.text().strip() or None
        settings.hlam = self.hlam_edit.text().strip() or None
        settings.game_dir = self.game_edit.text().strip() or None
        settings.game_install = self.install_edit.text().strip() or None
        settings.server_folder = self.folder_edit.text().strip().strip("/\\") or None
        settings.deploy_after_compile = self.deploy_box.isChecked()
        settings.workers = self.workers_spin.value()
        settings.hand_variants = self.hands_editor.variants()


class PlayerPreviewDialog(QDialog):
    """Project ▸ Player previews: which player models, in which pose, how
    big, where to."""

    def __init__(self, folder: str, categories: list[str], counts: dict[str | None, int],
                 pose_source: str, cache: Path, parent: QWidget | None = None) -> None:
        from PySide6.QtWidgets import QSpinBox

        from valve_qc_merger.preview.players import PLAYER_SIZES
        super().__init__(parent)
        self.setWindowTitle("Player previews")
        self._cache = cache
        layout = kit.dialog_layout(self)
        layout.addWidget(kit.header(
            "Player previews", "Every player model in a pose of your choice, from the front "
            "on a transparent background: a PNG per model named like it, a grid sheet and "
            "an HTML page (MOTD or a site). Auto puts the female shop pose on women and "
            "the male one on men (by the category, else the name); each model keeps its "
            "own proportions."))
        self.category_box = QComboBox()
        self.category_box.addItem(f"Every player model ({counts.get(None, 0)})", None)
        for category in categories:
            if counts.get(category):
                self.category_box.addItem(f"{category} ({counts[category]})", category)
        from valve_qc_merger.preview.players import saved_poses
        self.pose_choice = QComboBox()
        names = list(saved_poses())
        pairs = sorted({n.split("_", 1)[1] for n in names if n.startswith("female_")}
                       & {n.split("_", 1)[1] for n in names if n.startswith("male_")},
                       key=lambda k: (k != "shop_default", k))
        for suffix in pairs:
            self.pose_choice.addItem(f"Auto: {suffix.replace('_', ' ')} (female / male)",
                                     ("auto", suffix))
        for name in names:
            self.pose_choice.addItem(name.replace("_", " "), ("saved", name))
        self.pose_choice.addItem("From a model…", ("model", ""))
        self.pose_choice.addItem("Each model's own first frame", ("own", ""))
        self.pose_edit = QLineEdit(pose_source)
        self.pose_edit.setPlaceholderText("a model (.mdl or its folder) with the pose")
        self.pose_edit.editingFinished.connect(self._load_sequences)
        self.sequence_box = QComboBox()
        self.sequence_box.setToolTip("Its sequence (frame 0) — empty: each model's own first frame")
        self.size_box = QComboBox()
        for width, height in PLAYER_SIZES:
            self.size_box.addItem(f"{width} × {height}", (width, height))
        self.size_box.setCurrentIndex(2)
        self.yaw_spin = kit.number_spin(QSpinBox())
        self.yaw_spin.setRange(-60, 60)
        self.yaw_spin.setValue(20)
        self.yaw_spin.setSuffix("°")
        self.yaw_spin.setToolTip("0: facing the camera; 20: a three-quarter view")
        self.sheet_box = QCheckBox("Grid sheet (sheet.png), columns")
        self.sheet_box.setChecked(True)
        self.columns_spin = kit.number_spin(QSpinBox())
        self.columns_spin.setRange(1, 16)
        self.columns_spin.setValue(6)
        self.sheet_box.toggled.connect(self.columns_spin.setEnabled)
        sheet_row = QWidget()
        row = QHBoxLayout(sheet_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.sheet_box)
        row.addWidget(self.columns_spin)
        row.addStretch(1)
        self.folder_edit = QLineEdit(folder)
        form = kit.form()
        form.addRow("Players", self.category_box)
        form.addRow("Pose", self.pose_choice)
        self._model_row = _path_row(self.pose_edit, self._pick_pose)
        form.addRow("Pose model", self._model_row)
        form.addRow("Its pose", self.sequence_box)
        self._model_rows = (self._model_row, self.sequence_box,
                            form.labelForField(self._model_row),
                            form.labelForField(self.sequence_box))
        self.pose_choice.currentIndexChanged.connect(self._show_model_rows)
        self._show_model_rows()
        form.addRow("Image size", self.size_box)
        form.addRow("Turn", self.yaw_spin)
        form.addRow("", sheet_row)
        form.addRow("Save into", _path_row(self.folder_edit, self._pick))
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Make previews")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addSpacing(6)
        layout.addWidget(buttons)
        self.resize(620, self.sizeHint().height())
        if pose_source:
            self._load_sequences()

    def _show_model_rows(self) -> None:
        shown = (self.pose_choice.currentData() or ("",))[0] == "model"
        for widget in self._model_rows:
            if widget is not None:
                widget.setVisible(shown)

    def pose(self) -> tuple[str, str]:
        """("auto", suffix) | ("saved", name) | ("model", sequence) | ("own", "")."""
        kind, value = self.pose_choice.currentData() or ("own", "")
        if kind == "model":
            return ("model", self.sequence_box.currentData() or "")
        return (kind, value)

    def pose_folder(self) -> Path | None:
        """The pose source's decompiled folder (a .mdl read once into the cache)."""
        from valve_qc_merger.preview.players import pose_folder
        text = self.pose_edit.text().strip()
        if not text or not Path(text).exists():
            return None
        return pose_folder(Path(text), self._cache)

    def _load_sequences(self) -> None:
        from valve_qc_merger.preview.players import pose_sequences
        self.sequence_box.clear()
        self.sequence_box.addItem("(each model's own first frame)", "")
        try:
            folder = self.pose_folder()
            names = pose_sequences(folder) if folder is not None else []
        except Exception as exc:  # noqa: BLE001 - shown, not fatal
            self.sequence_box.setToolTip(f"Could not read the pose model: {exc}")
            return
        for name in names:
            self.sequence_box.addItem(name, name)
        if names:
            self.sequence_box.setCurrentIndex(1)

    def _pick_pose(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Model with the pose", self.pose_edit.text(),
                                              "Models (*.mdl *.qc)")
        if path:
            self.pose_edit.setText(str(Path(path).parent) if path.lower().endswith(".qc")
                                   else path)
            self._load_sequences()

    def _pick(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Save previews into",
                                                  self.folder_edit.text())
        if folder:
            self.folder_edit.setText(folder)


__all__ = ["HandsEditor", "NewProjectDialog", "PlayerPreviewDialog", "SettingsDialog"]


PREVIEW_SIZES = [(256, 128), (384, 192), (512, 256), (768, 384), (1024, 512)]


class PreviewDialog(QDialog):
    """Project ▸ Weapon previews: which view models, how big, where to."""

    def __init__(self, folder: str, categories: list[str], counts: dict[str | None, int],
                 parent: QWidget | None = None) -> None:
        from PySide6.QtWidgets import QSpinBox
        super().__init__(parent)
        self.setWindowTitle("Weapon previews")
        layout = kit.dialog_layout(self)
        layout.addWidget(kit.header(
            "Weapon previews", "A picture of every weapon for your players: drawn from its "
            "view model without the hands, side on, on a transparent background. You get "
            "one PNG per weapon, a grid sheet and an HTML catalog (MOTD or a site) with the "
            "asset notes as descriptions."))
        self.category_box = QComboBox()
        self.category_box.addItem(f"Every view model ({counts.get(None, 0)})", None)
        for category in categories:
            if counts.get(category):
                self.category_box.addItem(f"{category} ({counts[category]})", category)
        self.size_box = QComboBox()
        for width, height in PREVIEW_SIZES:
            self.size_box.addItem(f"{width} × {height}", (width, height))
        self.size_box.setCurrentIndex(2)
        self.left_box = QCheckBox("Barrel points left")
        self.sheet_box = QCheckBox("Grid sheet (sheet.png), columns")
        self.sheet_box.setChecked(True)
        self.columns_spin = kit.number_spin(QSpinBox())
        self.columns_spin.setRange(1, 16)
        self.columns_spin.setValue(4)
        self.sheet_box.toggled.connect(self.columns_spin.setEnabled)
        sheet_row = QWidget()
        row = QHBoxLayout(sheet_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.sheet_box)
        row.addWidget(self.columns_spin)
        row.addStretch(1)
        self.folder_edit = QLineEdit(folder)
        form = kit.form()
        form.addRow("Weapons", self.category_box)
        form.addRow("Image size", self.size_box)
        form.addRow("", self.left_box)
        form.addRow("", sheet_row)
        form.addRow("Save into", _path_row(self.folder_edit, self._pick))
        layout.addLayout(form)
        layout.addWidget(kit.hint(
            "Hands are found by bodygroup, texture, the stock CSO hand meshes or bone names; "
            "a weapon that is the hands (zombie claws, gauntlets) is drawn as it is and "
            "listed in the log."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Make previews")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addSpacing(6)
        layout.addWidget(buttons)
        self.resize(600, self.sizeHint().height())

    def _pick(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Save previews into",
                                                  self.folder_edit.text())
        if folder:
            self.folder_edit.setText(folder)
