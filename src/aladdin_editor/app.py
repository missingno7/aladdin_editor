from __future__ import annotations

import argparse
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox

from .catalog import AssetCatalog, AssetFile
from .formats.mz import parse_mz, header_lines
from .formats.pac import (
    BlockBank,
    LevelMap,
    inspect_pac,
    is_level_map_pac,
    level_block_bank_stem,
    parse_block_bank_pac,
    parse_level_map_pac,
    is_parallax_pac,
    parse_parallax_pac,
)
from .formats.rgb import parse_rgb_palette
from .formats.jam import parse_jam
from .formats.sprite import SpriteSheet, parse_sprite
from .formats.tables import parse_terminated_word_table
from .formats.specials import SpecialTable, parse_special_table
from .formats.floors import ContourBank, FloorTable, parse_contour_bank, parse_floor_table
from .formats.objects import (
    ObjectTable,
    extract_object_dispatch_pointers,
    object_dispatch_aliases,
    object_type_info,
    parse_object_table,
)
from .rendering import (
    IndexedSpritePreview,
    layer_counts,
    ppm_bytes,
    render_level_overview_rgb,
)


TABLE_EXTS = {".flr", ".obt", ".spe"}
SPRITE_EXTS = {".xis", ".xun"}


class AladdinBootstrapApp(tk.Tk):
    def __init__(self, game_data: Path) -> None:
        super().__init__()
        self.title("Aladdin DOS Editor / Graphics Viewer — bootstrap")
        self.geometry("1280x820")
        self.minsize(1024, 640)

        self.game_data = game_data
        self.catalog = AssetCatalog.scan(game_data)
        self.asset_by_iid: dict[str, AssetFile] = {}

        self._preview_level_paths: dict[str, Path] = {}
        self._preview_level_map: LevelMap | None = None
        self._preview_block_bank: BlockBank | None = None
        self._preview_parallax = None
        self._preview_objects: ObjectTable | None = None
        self._preview_specials: SpecialTable | None = None
        self._preview_floors: FloorTable | None = None
        self._preview_alt_floors: FloorTable | None = None
        self._preview_contours: ContourBank | None = None
        self._preview_object_sprites: dict[int, IndexedSpritePreview] = {}
        self._preview_palette: tuple[tuple[int, int, int], ...] = ()
        self._preview_object_palette: tuple[tuple[int, int, int], ...] = self._load_object_preview_palette()
        self._object_dispatch_pointers = self._load_object_dispatch_pointers()
        self._object_dispatch_aliases = object_dispatch_aliases(self._object_dispatch_pointers) if self._object_dispatch_pointers is not None else {}
        self._level_preview_photo = None
        self._level_preview_source_photo = None
        self._level_preview_drag_start: tuple[int, int] | None = None

        self._build_ui()
        self._populate_assets()
        self._populate_summary()
        self._populate_level_preview_levels()

    def _build_ui(self) -> None:
        toolbar = ttk.Frame(self, padding=(10, 8))
        toolbar.pack(fill=tk.X)
        ttk.Label(toolbar, text="Game data:").pack(side=tk.LEFT)
        ttk.Label(toolbar, text=str(self.game_data), font=("TkDefaultFont", 10, "bold")).pack(side=tk.LEFT, padx=(8, 18))
        ttk.Button(toolbar, text="Refresh", command=self._refresh).pack(side=tk.LEFT)

        notebook = ttk.Notebook(self)
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        self.level_preview_tab = ttk.Frame(notebook)
        self.assets_tab = ttk.Frame(notebook)
        self.exe_tab = ttk.Frame(notebook)
        self.notes_tab = ttk.Frame(notebook)
        notebook.add(self.level_preview_tab, text="Level preview")
        notebook.add(self.assets_tab, text="Asset browser")
        notebook.add(self.exe_tab, text="ALADDIN.EXE")
        notebook.add(self.notes_tab, text="Research notes")

        self._build_level_preview_tab()
        self._build_assets_tab()
        self._build_exe_tab()
        self._build_notes_tab()

    def _build_level_preview_tab(self) -> None:
        root = ttk.Frame(self.level_preview_tab, padding=10)
        root.pack(fill=tk.BOTH, expand=True)

        controls = ttk.Frame(root)
        controls.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(controls, text="Level:").pack(side=tk.LEFT)
        self.level_preview_level_var = tk.StringVar()
        self.level_preview_level_combo = ttk.Combobox(
            controls,
            textvariable=self.level_preview_level_var,
            state="readonly",
            width=10,
        )
        self.level_preview_level_combo.pack(side=tk.LEFT, padx=(6, 16))
        self.level_preview_level_combo.bind("<<ComboboxSelected>>", self._on_level_preview_level_selected)

        ttk.Label(controls, text="Zoom:").pack(side=tk.LEFT)
        self.level_preview_zoom_var = tk.StringVar(value="3×")
        self.level_preview_zoom_combo = ttk.Combobox(
            controls,
            textvariable=self.level_preview_zoom_var,
            state="readonly",
            width=6,
            values=("1×", "2×", "3×", "4×", "5×"),
        )
        self.level_preview_zoom_combo.pack(side=tk.LEFT, padx=(6, 16))
        self.level_preview_zoom_combo.bind("<<ComboboxSelected>>", lambda _event: self._render_level_preview())

        self.level_preview_show_parallax_var = tk.BooleanVar(value=True)
        self.level_preview_show_base_var = tk.BooleanVar(value=True)
        self.level_preview_show_object_sprites_var = tk.BooleanVar(value=True)
        self.level_preview_show_objects_var = tk.BooleanVar(value=True)
        self.level_preview_show_specials_var = tk.BooleanVar(value=True)
        self.level_preview_show_floors_var = tk.BooleanVar(value=False)
        self.level_preview_show_alt_floors_var = tk.BooleanVar(value=False)
        self.level_preview_show_foreground_var = tk.BooleanVar(value=True)
        for text, var in (
            ("Parallax", self.level_preview_show_parallax_var),
            ("Base tiles", self.level_preview_show_base_var),
            ("Known object sprites", self.level_preview_show_object_sprites_var),
            ("Object markers", self.level_preview_show_objects_var),
            ("Known special markers", self.level_preview_show_specials_var),
            ("Floor contours", self.level_preview_show_floors_var),
            ("ALT floor contours", self.level_preview_show_alt_floors_var),
            ("Foreground / priority tiles", self.level_preview_show_foreground_var),
        ):
            ttk.Checkbutton(controls, text=text, variable=var, command=self._render_level_preview).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Button(controls, text="Reset view", command=self._level_preview_reset_view).pack(side=tk.RIGHT)

        self.level_preview_status_var = tk.StringVar(value="")
        ttk.Label(root, textvariable=self.level_preview_status_var, anchor="w").pack(fill=tk.X, pady=(0, 4))
        self.level_preview_object_info_var = tk.StringVar(value="Click an object, known special marker, or visible floor contour to inspect its raw table entry.")
        ttk.Label(root, textvariable=self.level_preview_object_info_var, anchor="w", justify=tk.LEFT).pack(fill=tk.X, pady=(0, 8))

        preview_box = ttk.LabelFrame(root, text="Whole-level layered preview — drag directly in the level to pan", padding=6)
        preview_box.pack(fill=tk.BOTH, expand=True)
        self.level_preview_canvas = tk.Canvas(preview_box, bg="#101820", cursor="fleur", highlightthickness=0)
        self.level_preview_canvas.pack(fill=tk.BOTH, expand=True)
        self.level_preview_canvas.bind("<ButtonPress-1>", self._on_level_preview_pan_start)
        self.level_preview_canvas.bind("<B1-Motion>", self._on_level_preview_pan_drag)
        self.level_preview_canvas.bind("<ButtonRelease-1>", self._on_level_preview_pan_end)
        self.level_preview_canvas.bind("<MouseWheel>", self._on_level_preview_mousewheel)
        self.level_preview_canvas.bind("<Shift-MouseWheel>", self._on_level_preview_shift_mousewheel)
        self.level_preview_canvas.bind("<Configure>", lambda _event: self._render_level_preview())

    def _build_assets_tab(self) -> None:
        pane = ttk.Panedwindow(self.assets_tab, orient=tk.HORIZONTAL)
        pane.pack(fill=tk.BOTH, expand=True)

        left = ttk.Frame(pane, padding=8)
        right = ttk.Frame(pane, padding=8)
        pane.add(left, weight=2)
        pane.add(right, weight=3)

        columns = ("size", "ext")
        asset_tree_frame = ttk.Frame(left)
        asset_tree_frame.pack(fill=tk.BOTH, expand=True)
        self.asset_tree = ttk.Treeview(asset_tree_frame, columns=columns, show="tree headings", selectmode="browse")
        self.asset_tree.heading("#0", text="File")
        self.asset_tree.heading("size", text="Bytes")
        self.asset_tree.heading("ext", text="Ext")
        self.asset_tree.column("#0", width=280, stretch=True)
        self.asset_tree.column("size", width=90, anchor=tk.E, stretch=False)
        self.asset_tree.column("ext", width=70, anchor=tk.CENTER, stretch=False)
        self._grid_with_scrollbars(self.asset_tree, x=True)
        self.asset_tree.bind("<<TreeviewSelect>>", self._on_asset_selected)

        summary = ttk.LabelFrame(right, text="Selected asset", padding=10)
        summary.pack(fill=tk.X)
        asset_info_frame = ttk.Frame(summary)
        asset_info_frame.pack(fill=tk.X, expand=False)
        self.asset_info = tk.Text(asset_info_frame, height=7, wrap=tk.WORD)
        self._grid_with_scrollbars(self.asset_info)
        self.asset_info.configure(state=tk.DISABLED)

        self.preview_notebook = ttk.Notebook(right)
        self.preview_notebook.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

        self.palette_frame = ttk.Frame(self.preview_notebook, padding=10)
        self.jam_frame = ttk.Frame(self.preview_notebook, padding=10)
        self.table_frame = ttk.Frame(self.preview_notebook, padding=10)
        self.sprite_preview_frame = ttk.Frame(self.preview_notebook, padding=10)
        self.pac_frame = ttk.Frame(self.preview_notebook, padding=10)
        self.level_map_frame = ttk.Frame(self.preview_notebook, padding=10)
        self.parallax_frame = ttk.Frame(self.preview_notebook, padding=10)
        self.mz_frame = ttk.Frame(self.preview_notebook, padding=10)
        self.hex_frame = ttk.Frame(self.preview_notebook, padding=10)
        self._set_preview_tabs([(self.hex_frame, "Select an asset")])

        palette_canvas_frame = ttk.Frame(self.palette_frame)
        palette_canvas_frame.pack(fill=tk.BOTH, expand=True)
        self.palette_canvas = tk.Canvas(palette_canvas_frame, bg="white", height=280)
        self._grid_with_scrollbars(self.palette_canvas, x=True)

        jam_canvas_frame = ttk.Frame(self.jam_frame)
        jam_canvas_frame.pack(fill=tk.BOTH, expand=True)
        self.jam_canvas = tk.Canvas(jam_canvas_frame, bg="black")
        self._grid_with_scrollbars(self.jam_canvas, x=True)
        self._jam_photo = None

        tcols = ("key", "values", "count")
        table_tree_frame = ttk.Frame(self.table_frame)
        table_tree_frame.pack(fill=tk.BOTH, expand=True)
        self.table_tree = ttk.Treeview(table_tree_frame, columns=tcols, show="headings")
        for col, title, width in (("key", "Key", 120), ("values", "Values until FFFF", 520), ("count", "N", 60)):
            self.table_tree.heading(col, text=title)
            self.table_tree.column(col, width=width, stretch=(col == "values"))
        self._grid_with_scrollbars(self.table_tree, x=True)

        sprite_pane = ttk.Panedwindow(self.sprite_preview_frame, orient=tk.HORIZONTAL)
        sprite_pane.pack(fill=tk.BOTH, expand=True)
        sprite_left = ttk.Frame(sprite_pane)
        sprite_right = ttk.Frame(sprite_pane)
        sprite_pane.add(sprite_left, weight=2)
        sprite_pane.add(sprite_right, weight=3)

        scols = ("size", "encoded", "decoded", "offset")
        sprite_tree_frame = ttk.Frame(sprite_left)
        sprite_tree_frame.pack(fill=tk.BOTH, expand=True)
        self.sprite_tree = ttk.Treeview(sprite_tree_frame, columns=scols, show="tree headings", selectmode="browse", height=12)
        self.sprite_tree.heading("#0", text="Frame")
        for col, title, width in (
            ("size", "Size", 90),
            ("encoded", "Encoded", 80),
            ("decoded", "Decoded", 80),
            ("offset", "Offset", 90),
        ):
            self.sprite_tree.heading(col, text=title)
            self.sprite_tree.column(col, width=width, stretch=False)
        self.sprite_tree.column("#0", width=70, stretch=False)
        self._grid_with_scrollbars(self.sprite_tree, x=True)
        self.sprite_tree.bind("<<TreeviewSelect>>", self._on_sprite_frame_selected)

        sprite_info_frame = ttk.Frame(sprite_right)
        sprite_info_frame.pack(fill=tk.X)
        sprite_controls = ttk.Frame(sprite_info_frame)
        sprite_controls.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(sprite_controls, text="Palette:").pack(side=tk.LEFT)
        self.sprite_palette_var = tk.StringVar()
        self.sprite_palette_combo = ttk.Combobox(sprite_controls, textvariable=self.sprite_palette_var, state="readonly", width=24)
        self.sprite_palette_combo.pack(side=tk.LEFT, padx=(6, 0))
        self.sprite_palette_combo.bind("<<ComboboxSelected>>", self._on_sprite_palette_selected)
        sprite_info_text_frame = ttk.Frame(sprite_info_frame)
        sprite_info_text_frame.pack(fill=tk.X)
        self.sprite_info = tk.Text(sprite_info_text_frame, height=6, wrap=tk.WORD, font=("TkFixedFont", 10))
        self._grid_with_scrollbars(self.sprite_info)
        self.sprite_info.configure(state=tk.DISABLED)
        sprite_canvas_frame = ttk.Frame(sprite_right)
        sprite_canvas_frame.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        self.sprite_canvas = tk.Canvas(sprite_canvas_frame, bg="#202020")
        self._grid_with_scrollbars(self.sprite_canvas, x=True)
        self._sprite_sheet: SpriteSheet | None = None
        self._sprite_palette_options: dict[str, Path] = {}
        self._sprite_current_frame = 0
        self._sprite_photo = None

        self.level_map_info_var = tk.StringVar()
        ttk.Label(self.level_map_frame, textvariable=self.level_map_info_var, anchor="w", justify=tk.LEFT).pack(fill=tk.X)
        level_map_canvas_frame = ttk.Frame(self.level_map_frame)
        level_map_canvas_frame.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        self.level_map_canvas = tk.Canvas(level_map_canvas_frame, bg="#101820")
        self._grid_with_scrollbars(self.level_map_canvas, x=True)
        self._level_map_photo = None

        self.parallax_info_var = tk.StringVar()
        ttk.Label(self.parallax_frame, textvariable=self.parallax_info_var, anchor="w", justify=tk.LEFT).pack(fill=tk.X)
        parallax_canvas_frame = ttk.Frame(self.parallax_frame)
        parallax_canvas_frame.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        self.parallax_canvas = tk.Canvas(parallax_canvas_frame, bg="#101820")
        self._grid_with_scrollbars(self.parallax_canvas, x=True)
        self._parallax_photo = None

        pac_text_frame = ttk.Frame(self.pac_frame)
        pac_text_frame.pack(fill=tk.BOTH, expand=True)
        self.pac_text = tk.Text(pac_text_frame, wrap=tk.WORD, font=("TkFixedFont", 10))
        self._grid_with_scrollbars(self.pac_text)
        self.pac_text.configure(state=tk.DISABLED)

        mz_text_frame = ttk.Frame(self.mz_frame)
        mz_text_frame.pack(fill=tk.BOTH, expand=True)
        self.mz_text = tk.Text(mz_text_frame, wrap=tk.WORD, font=("TkFixedFont", 10))
        self._grid_with_scrollbars(self.mz_text)
        self.mz_text.configure(state=tk.DISABLED)

        hex_text_frame = ttk.Frame(self.hex_frame)
        hex_text_frame.pack(fill=tk.BOTH, expand=True)
        self.hex_text = tk.Text(hex_text_frame, wrap=tk.NONE, font=("TkFixedFont", 10))
        self._grid_with_scrollbars(self.hex_text, x=True)
        self.hex_text.configure(state=tk.DISABLED)

    @staticmethod
    def _grid_with_scrollbars(widget: tk.Widget, x: bool = False, y: bool = True) -> None:
        parent = widget.master
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        widget.grid(row=0, column=0, sticky="nsew")
        if y:
            y_scroll = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=widget.yview)
            y_scroll.grid(row=0, column=1, sticky="ns")
            widget.configure(yscrollcommand=y_scroll.set)
        if x:
            x_scroll = ttk.Scrollbar(parent, orient=tk.HORIZONTAL, command=widget.xview)
            x_scroll.grid(row=1, column=0, sticky="ew")
            widget.configure(xscrollcommand=x_scroll.set)

    def _build_exe_tab(self) -> None:
        pane = ttk.Panedwindow(self.exe_tab, orient=tk.HORIZONTAL)
        pane.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        left = ttk.LabelFrame(pane, text="MZ summary", padding=10)
        right = ttk.LabelFrame(pane, text="Embedded asset strings", padding=10)
        pane.add(left, weight=2)
        pane.add(right, weight=3)

        self.exe_summary = tk.Text(left, wrap=tk.WORD, font=("TkFixedFont", 10))
        self.exe_summary.pack(fill=tk.BOTH, expand=True)
        self.exe_summary.configure(state=tk.DISABLED)

        self.asset_string_tree = ttk.Treeview(right, columns=("offsets",), show="tree headings")
        self.asset_string_tree.heading("#0", text="Path string")
        self.asset_string_tree.heading("offsets", text="Load-image offsets")
        self.asset_string_tree.column("#0", width=390, stretch=True)
        self.asset_string_tree.column("offsets", width=220, stretch=True)
        self.asset_string_tree.pack(fill=tk.BOTH, expand=True)

    def _build_notes_tab(self) -> None:
        notes = tk.Text(self.notes_tab, wrap=tk.WORD, font=("TkDefaultFont", 11))
        notes.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        notes.insert(tk.END, (
            "Project bootstrap goals:\n\n"
            "1. Identify ALADDIN.EXE file loaders and format dispatch.\n"
            "2. Decode M?_BLK.PAC tile graphics and map cell semantics.\n"
            "3. Render M?_BLK + L?_MAP + P?_PAR in a level canvas.\n"
            "   The main Level preview tab now composites parallax, the base tile pass, and the priority foreground pass.\n"
            "4. Correlate OBT/SPE/FLR word tables with tile IDs and gameplay.\n"
            "5. Decode XIS/XUN sprites for a true graphics viewer and object atlas.\n\n"
            "Current strongest lead: PAC streams are decoded; L?_MAP.PAC yields width, height, and u16 cell grids, "
            "while P?_PAR.PAC decodes as a 256-pixel-high indexed parallax bitmap."
        ))
        notes.configure(state=tk.DISABLED)

    def _refresh(self) -> None:
        self.catalog = AssetCatalog.scan(self.game_data)
        self._populate_assets()
        self._populate_summary()
        self._populate_level_preview_levels()

    def _populate_assets(self) -> None:
        self.asset_tree.delete(*self.asset_tree.get_children())
        self.asset_by_iid.clear()
        for i, asset in enumerate(self.catalog.files):
            iid = f"asset-{i}"
            self.asset_by_iid[iid] = asset
            self.asset_tree.insert("", tk.END, iid=iid, text=asset.path.name, values=(asset.size, asset.extension or "—"))

    def _populate_summary(self) -> None:
        exe_path = self.game_data / "aladdin.exe"
        try:
            image = parse_mz(exe_path)
        except Exception as exc:  # pragma: no cover - UI reporting path
            self._set_text(self.exe_summary, f"Failed to parse {exe_path}:\n{exc}")
            return

        self._set_text(self.exe_summary, "\n".join(header_lines(image)))
        self.asset_string_tree.delete(*self.asset_string_tree.get_children())
        for path in image.embedded_asset_paths():
            offsets = image.find_ascii_offsets(path)
            offsets_text = ", ".join(f"0x{x:05X}" for x in offsets)
            self.asset_string_tree.insert("", tk.END, text=path, values=(offsets_text,))

    def _on_asset_selected(self, _event: object) -> None:
        selection = self.asset_tree.selection()
        if not selection:
            return
        asset = self.asset_by_iid[selection[0]]
        self._show_asset(asset)

    def _show_asset(self, asset: AssetFile) -> None:
        lines = [
            f"File: {asset.path.name}",
            f"Path: {asset.path}",
            f"Size: {asset.size} bytes",
            f"Extension: {asset.extension or '—'}",
        ]
        self._set_text(self.asset_info, "\n".join(lines))
        raw = asset.path.read_bytes()
        self._show_hex_prefix(raw)
        self._clear_palette()
        self._clear_jam()
        self._clear_table()
        self._clear_sprite()
        self._clear_pac()
        self._clear_level_map()
        self._clear_parallax()
        self._clear_mz()

        if asset.extension == ".rgb":
            self._set_preview_tabs([(self.palette_frame, "Palette preview")])
            try:
                self._show_palette(asset.path)
            except Exception as exc:
                messagebox.showerror("Palette parse error", str(exc))
        elif asset.extension == ".jam":
            self._set_preview_tabs([(self.jam_frame, "JAM image")])
            try:
                self._show_jam(asset.path)
            except Exception as exc:
                messagebox.showerror("JAM parse error", str(exc))
        elif asset.extension in TABLE_EXTS:
            self._set_preview_tabs([(self.table_frame, f"{asset.extension.upper()[1:]} table")])
            try:
                self._show_table(asset.path)
            except Exception as exc:
                messagebox.showerror("Table parse error", str(exc))
        elif asset.extension in SPRITE_EXTS:
            self._set_preview_tabs([(self.sprite_preview_frame, f"{asset.extension.upper()[1:]} sprite")])
            try:
                self._show_sprite(asset.path)
            except Exception as exc:
                messagebox.showerror("Sprite parse error", str(exc))
        elif asset.extension == ".pac":
            tabs = [(self.pac_frame, "PAC metadata")]
            if is_level_map_pac(asset.path):
                tabs.insert(0, (self.level_map_frame, "Level map"))
            elif is_parallax_pac(asset.path):
                tabs.insert(0, (self.parallax_frame, "Parallax bitmap"))
            self._set_preview_tabs(tabs)
            try:
                self._show_pac(asset.path)
                if is_level_map_pac(asset.path):
                    self._show_level_map(asset.path)
                elif is_parallax_pac(asset.path):
                    self._show_parallax(asset.path)
            except Exception as exc:
                messagebox.showerror("PAC parse error", str(exc))
        elif asset.extension == ".exe":
            self._set_preview_tabs([(self.mz_frame, "MZ executable")])
            try:
                self._show_mz(asset.path)
            except Exception as exc:
                messagebox.showerror("EXE parse error", str(exc))
        else:
            label = f"{asset.extension.upper()[1:]} bytes" if asset.extension else "Raw bytes"
            self._set_preview_tabs([(self.hex_frame, label)])

    def _set_preview_tabs(self, tabs: list[tuple[ttk.Frame, str]]) -> None:
        for tab_id in self.preview_notebook.tabs():
            self.preview_notebook.forget(tab_id)
        for frame, text in tabs:
            self.preview_notebook.add(frame, text=text)
        if tabs:
            self.preview_notebook.select(tabs[0][0])

    def _load_object_preview_palette(self) -> tuple[tuple[int, int, int], ...]:
        palette_path = self.game_data / "al_rgb.rgb"
        if not palette_path.exists():
            return ()
        try:
            return parse_rgb_palette(palette_path).rgb888()
        except Exception:
            return ()

    def _load_object_dispatch_pointers(self) -> tuple[int, ...] | None:
        exe_path = self.game_data / "aladdin.exe"
        if not exe_path.exists():
            return None
        try:
            return extract_object_dispatch_pointers(parse_mz(exe_path).load_image)
        except Exception:
            return None

    def _load_preview_object_sprites(self, objects: ObjectTable | None) -> dict[int, IndexedSpritePreview]:
        if objects is None:
            return {}
        previews: dict[int, IndexedSpritePreview] = {}
        for type_code in objects.type_codes:
            info = object_type_info(type_code)
            if info is None or not info.preview_sprite:
                continue
            path = self.game_data / info.preview_sprite
            if not path.exists():
                continue
            try:
                sheet = parse_sprite(path)
                frame = sheet.frames[0]
                pixels = sheet.decode_xis_frame_indices(0) if sheet.is_xis else sheet.decode_xun_frame_indices(0)
            except Exception:
                continue
            previews[type_code] = IndexedSpritePreview(
                source_name=path.name,
                width=frame.width,
                height=frame.height,
                pixels=pixels,
                anchor_x=frame.width // 2,
                anchor_y=max(0, frame.height - 1),
            )
        return previews

    def _inspect_level_preview_object(self, event: tk.Event) -> None:
        zoom = self._level_preview_zoom()
        world_x = self.level_preview_canvas.canvasx(int(event.x)) / zoom
        world_y = self.level_preview_canvas.canvasy(int(event.y)) / zoom

        candidates: list[tuple[float, str, object]] = []
        objects = self._preview_objects
        if objects is not None:
            for item in objects.instances:
                distance_sq = (item.x_px - world_x) ** 2 + (item.y_px - world_y) ** 2
                if distance_sq <= 18 ** 2:
                    candidates.append((distance_sq, "object", item))

        specials = self._preview_specials
        if specials is not None:
            for item in specials.known_instances:
                distance_sq = (item.x_px - world_x) ** 2 + (item.y_px - world_y) ** 2
                if distance_sq <= 14 ** 2:
                    candidates.append((distance_sq, "special", item))

        contours = self._preview_contours
        if contours is not None:
            floor_tables: list[FloorTable] = []
            if self.level_preview_show_floors_var.get() and self._preview_floors is not None:
                floor_tables.append(self._preview_floors)
            if self.level_preview_show_alt_floors_var.get() and self._preview_alt_floors is not None:
                floor_tables.append(self._preview_alt_floors)
            for table in floor_tables:
                for item in table.instances:
                    points = item.contour_points(contours)
                    if not points:
                        continue
                    nearest_point_sq = min((x - world_x) ** 2 + (y - world_y) ** 2 for x, y in points)
                    if nearest_point_sq <= 12 ** 2:
                        candidates.append((nearest_point_sq, "floor", item))

        if not candidates:
            self.level_preview_object_info_var.set("No object, known special marker, or visible floor contour near the clicked position.")
            return

        _distance_sq, kind, nearest = min(candidates, key=lambda item: item[0])
        if kind == "special":
            info = nearest.type_info
            semantic = info.name if info is not None else "unknown"
            confidence = info.confidence if info is not None else "—"
            category = info.category if info is not None else "—"
            note = info.note if info is not None else "—"
            self.level_preview_object_info_var.set(
                f"Selected SPE S{nearest.code:02X} {semantic} | confidence {confidence} | category {category} | "
                f"cell {nearest.x_unit},{nearest.y_unit} / marker {nearest.x_px},{nearest.y_px}px | "
                f"raw 0x{nearest.raw_value:04X} | SPE entry {nearest.entry_index}:{nearest.value_index} | {note}"
            )
            return

        if kind == "floor":
            profile = self._preview_contours.profile(nearest.profile_index) if self._preview_contours is not None else None
            samples = "—" if profile is None else ",".join(str(value) for value in profile.samples)
            nonzero = "—" if profile is None else str(profile.nonzero_count)
            self.level_preview_object_info_var.set(
                f"Selected {nearest.source_kind} contour profile {nearest.profile_index} | "
                f"cell {nearest.x_unit},{nearest.y_unit} / base {nearest.x_px},{nearest.y_px}px | "
                f"raw 0x{nearest.raw_value:04X} | {nearest.source_kind} entry {nearest.entry_index}:{nearest.value_index} | "
                f"nonzero samples {nonzero}/16 | raw CON samples [{samples}]"
            )
            return

        info = nearest.type_info
        semantic = info.name if info is not None else "unknown"
        confidence = info.confidence if info is not None else "—"
        sprite_assets = ", ".join(info.sprite_assets) if info is not None and info.sprite_assets else "—"
        generator = "—"
        generator_aliases = "—"
        if self._object_dispatch_pointers is not None:
            generator_value = self._object_dispatch_pointers[nearest.type_code]
            generator = f"0x{generator_value:04X}"
            aliases = self._object_dispatch_aliases.get(generator_value, ())
            generator_aliases = ", ".join(f"T{code:02X}" for code in aliases)
        self.level_preview_object_info_var.set(
            f"Selected T{nearest.type_code:02X} {semantic} | confidence {confidence} | "
            f"pos {nearest.x_px},{nearest.y_px}px | raw 0x{nearest.raw_value:04X} | "
            f"OBT entry {nearest.entry_index}:{nearest.value_index} | dispatch byte +0x{nearest.dispatch_offset:03X}, "
            f"generator {generator} | generator aliases {generator_aliases} | sprite assets {sprite_assets}"
        )

    def _populate_level_preview_levels(self) -> None:
        self._preview_level_paths = {path.stem.lower().replace("_map", "").upper(): path for path in sorted(self.game_data.glob("l*_map.pac"))}
        names = list(self._preview_level_paths)
        self.level_preview_level_combo.configure(values=names, state="readonly" if names else tk.DISABLED)
        if not names:
            self.level_preview_level_var.set("")
            self._clear_level_preview()
            return
        current = self.level_preview_level_var.get()
        if current not in self._preview_level_paths:
            current = names[0]
            self.level_preview_level_var.set(current)
        self._load_level_preview_level(current)

    def _on_level_preview_level_selected(self, _event: object) -> None:
        self._load_level_preview_level(self.level_preview_level_var.get())

    def _load_level_preview_level(self, level_name: str) -> None:
        path = self._preview_level_paths.get(level_name)
        if path is None:
            self._clear_level_preview()
            return
        try:
            level_map = parse_level_map_pac(path)
            block_stem = level_block_bank_stem(path)
            if block_stem is None:
                raise ValueError(f"{path.name}: no known block-bank mapping")
            block_path = self.game_data / f"{block_stem}_blk.pac"
            palette_path = self.game_data / f"{block_stem}_rgb.rgb"
            if not block_path.exists() or not palette_path.exists():
                raise ValueError(f"{path.name}: missing {block_path.name} or {palette_path.name}")
            block_bank = parse_block_bank_pac(block_path)
            palette = parse_rgb_palette(palette_path).rgb888()
            parallax_path = self.game_data / f"p{level_name[1:].lower()}_par.pac"
            parallax = parse_parallax_pac(parallax_path) if parallax_path.exists() else None
            objects_path = self.game_data / f"{level_name.lower()}_obt.obt"
            objects = parse_object_table(objects_path) if objects_path.exists() else None
            specials_path = self.game_data / f"{level_name.lower()}_spe.spe"
            specials = parse_special_table(specials_path) if specials_path.exists() else None
            floors_path = self.game_data / f"{level_name.lower()}_flr.flr"
            alt_floors_path = self.game_data / f"{level_name.lower()}_alt.flr"
            floors = parse_floor_table(floors_path, source_kind="FLR") if floors_path.exists() else None
            alt_floors = parse_floor_table(alt_floors_path, source_kind="ALT") if alt_floors_path.exists() else None
            contour_path = self.game_data / f"{block_stem}_con.flr"
            contours = parse_contour_bank(contour_path) if contour_path.exists() else None
            object_sprites = self._load_preview_object_sprites(objects)
        except Exception as exc:
            self._clear_level_preview()
            self.level_preview_status_var.set(f"Failed to load {level_name}: {exc}")
            return

        self._preview_level_map = level_map
        self._preview_block_bank = block_bank
        self._preview_palette = palette
        self._preview_parallax = parallax
        self._preview_objects = objects
        self._preview_specials = specials
        self._preview_floors = floors
        self._preview_alt_floors = alt_floors
        self._preview_contours = contours
        self._preview_object_sprites = object_sprites
        self.level_preview_object_info_var.set("Click an object, known special marker, or visible floor contour to inspect its raw table entry.")
        self._render_level_preview(reset_view=True)

    def _level_preview_zoom(self) -> int:
        value = self.level_preview_zoom_var.get().strip().replace("×", "")
        try:
            zoom = int(value)
        except ValueError:
            zoom = 3
        return max(1, min(5, zoom))

    def _on_level_preview_pan_start(self, event: tk.Event) -> None:
        self._level_preview_drag_start = (int(event.x), int(event.y))
        self.level_preview_canvas.scan_mark(int(event.x), int(event.y))

    def _on_level_preview_pan_drag(self, event: tk.Event) -> None:
        if self._level_preview_drag_start is None:
            return
        self.level_preview_canvas.scan_dragto(int(event.x), int(event.y), gain=1)

    def _on_level_preview_pan_end(self, event: tk.Event) -> None:
        start = self._level_preview_drag_start
        self._level_preview_drag_start = None
        if start is None:
            return
        if abs(int(event.x) - start[0]) <= 3 and abs(int(event.y) - start[1]) <= 3:
            self._inspect_level_preview_object(event)

    def _on_level_preview_mousewheel(self, event: tk.Event) -> None:
        if self._preview_level_map is None:
            return
        direction = -1 if event.delta > 0 else 1
        self.level_preview_canvas.yview_scroll(direction * 3, "units")

    def _on_level_preview_shift_mousewheel(self, event: tk.Event) -> None:
        if self._preview_level_map is None:
            return
        direction = -1 if event.delta > 0 else 1
        self.level_preview_canvas.xview_scroll(direction * 3, "units")

    def _level_preview_reset_view(self) -> None:
        self.level_preview_canvas.xview_moveto(0)
        self.level_preview_canvas.yview_moveto(0)

    def _render_level_preview(self, reset_view: bool = False) -> None:
        level_map = self._preview_level_map
        block_bank = self._preview_block_bank
        if level_map is None or block_bank is None:
            return

        map_w = level_map.width * 8
        map_h = level_map.height * 8
        rgb = render_level_overview_rgb(
            level_map,
            block_bank,
            self._preview_palette,
            parallax=self._preview_parallax,
            object_table=self._preview_objects,
            object_sprites=self._preview_object_sprites,
            object_palette=self._preview_object_palette,
            show_parallax=self.level_preview_show_parallax_var.get(),
            show_base_tiles=self.level_preview_show_base_var.get(),
            show_known_object_sprites=self.level_preview_show_object_sprites_var.get(),
            show_foreground_tiles=self.level_preview_show_foreground_var.get(),
        )
        ppm = ppm_bytes(map_w, map_h, rgb)
        source_photo = tk.PhotoImage(data=ppm, format="PPM")
        zoom = self._level_preview_zoom()
        photo = source_photo.zoom(zoom, zoom) if zoom > 1 else source_photo
        self._level_preview_source_photo = source_photo
        self._level_preview_photo = photo

        previous_x = self.level_preview_canvas.xview()[0] if not reset_view else 0.0
        previous_y = self.level_preview_canvas.yview()[0] if not reset_view else 0.0

        self.level_preview_canvas.delete("all")
        draw_w = map_w * zoom
        draw_h = map_h * zoom
        self.level_preview_canvas.create_image(0, 0, anchor="nw", image=photo)

        visible_objects = 0
        if self.level_preview_show_objects_var.get() and self._preview_objects is not None:
            visible_objects = self._draw_level_preview_objects(zoom)
        visible_specials = 0
        if self.level_preview_show_specials_var.get() and self._preview_specials is not None:
            visible_specials = self._draw_level_preview_specials(zoom)
        visible_floors = 0
        if self.level_preview_show_floors_var.get() and self._preview_floors is not None and self._preview_contours is not None:
            visible_floors = self._draw_level_preview_floors(self._preview_floors, self._preview_contours, zoom, color="#00E5FF")
        visible_alt_floors = 0
        if self.level_preview_show_alt_floors_var.get() and self._preview_alt_floors is not None and self._preview_contours is not None:
            visible_alt_floors = self._draw_level_preview_floors(self._preview_alt_floors, self._preview_contours, zoom, color="#FF4FD8")

        canvas_w = max(1, self.level_preview_canvas.winfo_width())
        canvas_h = max(1, self.level_preview_canvas.winfo_height())
        self.level_preview_canvas.configure(scrollregion=(0, 0, max(canvas_w, draw_w), max(canvas_h, draw_h)))
        self.level_preview_canvas.xview_moveto(previous_x)
        self.level_preview_canvas.yview_moveto(previous_y)

        layers = layer_counts(level_map)
        parallax_name = self._preview_parallax.path.name if self._preview_parallax is not None else "none"
        object_count = len(self._preview_objects.instances) if self._preview_objects is not None else 0
        special_count = len(self._preview_specials.instances) if self._preview_specials is not None else 0
        known_special_count = len(self._preview_specials.known_instances) if self._preview_specials is not None else 0
        floor_count = len(self._preview_floors.instances) if self._preview_floors is not None else 0
        alt_floor_count = len(self._preview_alt_floors.instances) if self._preview_alt_floors is not None else 0
        contour_count = self._preview_contours.profile_count if self._preview_contours is not None else 0
        recognized_sprite_codes = len(self._preview_object_sprites)
        self.level_preview_status_var.set(
            f"{self.level_preview_level_var.get()} — whole map {map_w}×{map_h} px / "
            f"{level_map.width}×{level_map.height} cells | zoom {zoom}× | "
            f"parallax {parallax_name} stretched as editor background | "
            f"base {layers.base_count}, foreground {layers.foreground_count}, "
            f"objects {object_count} total / {visible_objects} markers, "
            f"specials {special_count} total / {known_special_count} named / {visible_specials} markers, "
            f"FLR {floor_count} / {visible_floors} contours, ALT {alt_floor_count} / {visible_alt_floors} contours, "
            f"CON profiles {contour_count}, known sprite bindings {recognized_sprite_codes}"
        )

    def _draw_level_preview_objects(self, zoom: int) -> int:
        objects = self._preview_objects
        if objects is None:
            return 0
        visible = 0
        for item in objects.instances:
            visible += 1
            cx = item.x_px * zoom
            cy = item.y_px * zoom
            radius = max(3, zoom * 2)
            self.level_preview_canvas.create_oval(
                cx - radius,
                cy - radius,
                cx + radius,
                cy + radius,
                outline="#ff4dd2",
                width=max(1, zoom // 2),
                tags=("object-overlay",),
            )
            if zoom >= 2:
                self.level_preview_canvas.create_text(
                    cx + radius + 2,
                    cy - radius - 1,
                    anchor="sw",
                    text=item.display_label,
                    fill="#ffe8f8",
                    font=("TkDefaultFont", 8, "bold"),
                    tags=("object-overlay",),
                )
        return visible

    def _draw_level_preview_specials(self, zoom: int) -> int:
        specials = self._preview_specials
        if specials is None:
            return 0
        visible = 0
        for item in specials.known_instances:
            visible += 1
            info = item.type_info
            category = info.category if info is not None else "unknown"
            if category == "hazard":
                outline = "#ff8a24"
                fill = "#3d1800"
            elif category == "climb":
                outline = "#4de8ff"
                fill = "#002d38"
            elif category == "ledge":
                outline = "#b7ff4d"
                fill = "#263800"
            else:
                outline = "#fff04d"
                fill = "#332d00"
            cx = item.x_px * zoom
            cy = item.y_px * zoom
            half = max(3, zoom * 2)
            self.level_preview_canvas.create_rectangle(
                cx - half,
                cy - half,
                cx + half,
                cy + half,
                outline=outline,
                fill=fill,
                stipple="gray50",
                width=max(1, zoom // 2),
                tags=("special-overlay",),
            )
            if zoom >= 2:
                self.level_preview_canvas.create_text(
                    cx + half + 2,
                    cy + half + 1,
                    anchor="nw",
                    text=f"S{item.code:02X}",
                    fill=outline,
                    font=("TkDefaultFont", 8, "bold"),
                    tags=("special-overlay",),
                )
        return visible

    def _draw_level_preview_floors(self, floors: FloorTable, contours: ContourBank, zoom: int, *, color: str) -> int:
        visible = 0
        for item in floors.instances:
            runs = item.contour_runs(contours)
            if not runs:
                continue
            for run in runs:
                if not run:
                    continue
                visible += 1
                coords: list[float] = []
                for x, y in run:
                    coords.extend((x * zoom, y * zoom))
                if len(run) == 1:
                    x, y = run[0]
                    radius = max(1, zoom // 2)
                    self.level_preview_canvas.create_oval(
                        x * zoom - radius,
                        y * zoom - radius,
                        x * zoom + radius,
                        y * zoom + radius,
                        outline=color,
                        fill=color,
                        tags=("floor-overlay",),
                    )
                else:
                    self.level_preview_canvas.create_line(
                        *coords,
                        fill=color,
                        width=max(1, zoom),
                        tags=("floor-overlay",),
                    )
            if zoom >= 3:
                first_points = item.contour_points(contours)
                if first_points:
                    x, y = first_points[0]
                    self.level_preview_canvas.create_text(
                        x * zoom,
                        y * zoom - max(4, zoom * 2),
                        anchor="sw",
                        text=item.label,
                        fill=color,
                        font=("TkDefaultFont", 7, "bold"),
                        tags=("floor-overlay",),
                    )
        return visible

    def _clear_level_preview(self) -> None:
        self._preview_level_map = None
        self._preview_block_bank = None
        self._preview_parallax = None
        self._preview_objects = None
        self._preview_specials = None
        self._preview_floors = None
        self._preview_alt_floors = None
        self._preview_contours = None
        self._preview_object_sprites = {}
        self._preview_palette = ()
        self._level_preview_photo = None
        self._level_preview_source_photo = None
        self._level_preview_drag_start = None
        self.level_preview_canvas.delete("all")
        self.level_preview_canvas.configure(scrollregion=(0, 0, 0, 0))
        self.level_preview_status_var.set("")
        self.level_preview_object_info_var.set("Click an object, known special marker, or visible floor contour to inspect its raw table entry.")

    def _show_palette(self, path: Path) -> None:
        palette = parse_rgb_palette(path)
        colors = palette.rgb888()
        self.palette_canvas.delete("all")
        width = max(self.palette_canvas.winfo_width(), 600)
        cols = 16
        cell_w = max(28, width // cols)
        cell_h = 42
        for idx, (r, g, b) in enumerate(colors):
            row, col = divmod(idx, cols)
            x0, y0 = col * cell_w, row * cell_h
            x1, y1 = x0 + cell_w - 2, y0 + cell_h - 2
            fill = f"#{r:02x}{g:02x}{b:02x}"
            self.palette_canvas.create_rectangle(x0, y0, x1, y1, fill=fill, outline="black")
            self.palette_canvas.create_text(x0 + 4, y0 + 4, anchor="nw", text=str(idx), fill="white" if r + g + b < 260 else "black")
        self.palette_canvas.configure(scrollregion=self.palette_canvas.bbox("all"))

    def _show_jam(self, path: Path) -> None:
        image = parse_jam(path)
        photo = tk.PhotoImage(data=image.ppm_bytes(), format="PPM")
        self._jam_photo = photo
        self.jam_canvas.delete("all")
        self.jam_canvas.create_image(0, 0, anchor="nw", image=photo)
        self.jam_canvas.configure(scrollregion=(0, 0, image.width, image.height))

    def _show_table(self, path: Path) -> None:
        table = parse_terminated_word_table(path)
        for entry in table.entries:
            self.table_tree.insert("", tk.END, values=(f"0x{entry.key:04X}", entry.format_values(), len(entry.values)))

    def _show_sprite(self, path: Path) -> None:
        sheet = parse_sprite(path)
        self._sprite_sheet = sheet
        self._populate_sprite_palettes(path)
        palette_name = self.sprite_palette_var.get() or "fallback"
        self._set_text(self.sprite_info, (
            f"Format: {sheet.format_name} (0x{sheet.format_code:04X})\n"
            f"Frames: {sheet.frame_count}\n"
            f"Data offset: 0x{sheet.data_offset:04X}\n"
            f"Render: {'XIS draw stream' if sheet.is_xis else 'XUN global RLE + packed VGA preview'}\n"
            f"Palette: {palette_name}"
        ))
        for frame in sheet.frames:
            decoded = "" if frame.decoded_size is None else str(frame.decoded_size)
            encoded = frame.encoded_size if sheet.is_xis else ("global" if frame.index else f"global {frame.encoded_size}")
            offset = f"0x{frame.payload_offset:04X}" if sheet.is_xis else f"decoded 0x{frame.decoded_offset:04X}"
            self.sprite_tree.insert(
                "",
                tk.END,
                iid=f"sprite-{frame.index}",
                text=str(frame.index),
                values=(f"{frame.width}x{frame.height}", encoded, decoded, offset),
            )
        if sheet.frames:
            self.sprite_tree.selection_set("sprite-0")
            self.sprite_tree.focus("sprite-0")
            self._render_sprite_frame(0)

    def _on_sprite_frame_selected(self, _event: object) -> None:
        selection = self.sprite_tree.selection()
        if not selection:
            return
        self._render_sprite_frame(int(selection[0].split("-", 1)[1]))

    def _on_sprite_palette_selected(self, _event: object) -> None:
        if self._sprite_sheet is not None:
            self._render_sprite_frame(self._sprite_current_frame)

    def _render_sprite_frame(self, index: int) -> None:
        if self._sprite_sheet is None:
            return
        sheet = self._sprite_sheet
        self._sprite_current_frame = index
        self.sprite_canvas.delete("all")
        self._sprite_photo = None
        frame = sheet.frames[index]
        photo = tk.PhotoImage(data=sheet.frame_ppm_bytes(index, self._sprite_palette()), format="PPM")
        self._sprite_photo = photo
        scale = max(1, min(4, 360 // max(frame.width, 1), 360 // max(frame.height, 1)))
        image = photo.zoom(scale, scale) if scale > 1 else photo
        self._sprite_photo = image
        self.sprite_canvas.create_image(12, 12, anchor="nw", image=image)
        self.sprite_canvas.configure(scrollregion=(0, 0, frame.width * scale + 24, frame.height * scale + 24))
        self.sprite_canvas.xview_moveto(0)
        self.sprite_canvas.yview_moveto(0)

    def _populate_sprite_palettes(self, sprite_path: Path) -> None:
        self._sprite_palette_options = {path.name: path for path in sorted(self.game_data.glob("*.rgb"))}
        names = list(self._sprite_palette_options)
        self.sprite_palette_combo.configure(values=names, state="readonly" if names else tk.DISABLED)
        default_path = self._default_sprite_palette_path(sprite_path)
        if default_path is not None:
            self.sprite_palette_var.set(default_path.name)
        elif names:
            self.sprite_palette_var.set(names[0])
        else:
            self.sprite_palette_var.set("")

    def _default_sprite_palette_path(self, sprite_path: Path) -> Path | None:
        exact = sprite_path.with_suffix(".rgb")
        if exact.exists():
            return exact
        stem = sprite_path.stem.lower()
        candidates: list[str] = []
        if stem.startswith("stat"):
            candidates.append("status.rgb")
        if stem in {"para3", "par3"}:
            candidates.append("para3.rgb")
        candidates.append("al_rgb.rgb")
        for name in candidates:
            path = self.game_data / name
            if path.exists():
                return path
        return None

    def _sprite_palette(self) -> tuple[tuple[int, int, int], ...]:
        palette_path = self._sprite_palette_options.get(self.sprite_palette_var.get(), self.game_data / "al_rgb.rgb")
        if palette_path.exists():
            colors = parse_rgb_palette(palette_path).rgb888()
            if len(colors) >= 16:
                return colors[:16]
        return (
            (0, 0, 0), (36, 36, 36), (72, 72, 72), (108, 108, 108),
            (144, 64, 40), (208, 96, 56), (240, 164, 72), (252, 220, 116),
            (40, 72, 144), (56, 120, 196), (88, 176, 224), (152, 224, 244),
            (48, 128, 72), (92, 184, 92), (176, 220, 112), (252, 252, 220),
        )

    def _show_pac(self, path: Path) -> None:
        info = inspect_pac(path)
        lines = [
            f"Family: {info.family}",
            f"First PAC tag: 0x{info.first_tag:02X}",
            f"Packed size: {info.packed_size} bytes",
            f"Unpacked size: {info.unpacked_size} bytes",
            f"Consumed packed bytes: {info.consumed}",
            f"Terminated: {'yes' if info.terminated else 'no'}",
        ]
        if info.width is not None and info.height is not None:
            lines.append(f"Dimensions: {info.width} x {info.height}")
            if info.family == "level map":
                lines.extend([
                    f"Cells: {info.cell_count}",
                    f"Decoded map payload: {4 + (info.cell_count or 0) * 2} bytes",
                ])
            elif info.family == "parallax bitmap":
                lines.extend([
                    f"Indexed pixels: {info.cell_count}",
                    "Interpretation: one 8-bit indexed parallax/background bitmap.",
                ])
        else:
            lines.extend([
                "",
                "Generic PAC stream decoded. This subfamily still needs a domain-specific renderer.",
            ])
        self._set_text(self.pac_text, "\n".join(lines))

    def _show_level_map(self, path: Path) -> None:
        level_map = parse_level_map_pac(path)
        block_stem = level_block_bank_stem(path)
        block_bank = None
        palette: tuple[tuple[int, int, int], ...] | None = None
        if block_stem is not None:
            block_path = self.game_data / f"{block_stem}_blk.pac"
            palette_path = self.game_data / f"{block_stem}_rgb.rgb"
            if block_path.exists():
                block_bank = parse_block_bank_pac(block_path)
            if palette_path.exists():
                palette = parse_rgb_palette(palette_path).rgb888()
        self.level_map_info_var.set(
            f"{level_map.width} x {level_map.height} cells | "
            f"{level_map.unique_tiles} unique tile IDs | "
            f"packed {level_map.decoded.packed_size} -> unpacked {level_map.decoded.unpacked_size} bytes | "
            f"{block_stem.upper() if block_stem else 'no'} block bank"
        )
        if block_bank is not None and palette is not None:
            ppm = self._level_tile_ppm(level_map, block_bank, palette)
            width = level_map.width * 8
            height = level_map.height * 8
        else:
            scale = self._level_map_scale(level_map)
            ppm = self._level_map_ppm(level_map, scale)
            width = level_map.width * scale
            height = level_map.height * scale
        photo = tk.PhotoImage(data=ppm, format="PPM")
        self._level_map_photo = photo
        self.level_map_canvas.delete("all")
        self.level_map_canvas.create_image(0, 0, anchor="nw", image=photo)
        self.level_map_canvas.configure(scrollregion=(0, 0, width, height))
        self.level_map_canvas.xview_moveto(0)
        self.level_map_canvas.yview_moveto(0)

    def _show_parallax(self, path: Path) -> None:
        parallax = parse_parallax_pac(path)
        palette_path = self._default_parallax_palette_path(path)
        palette = parse_rgb_palette(palette_path).rgb888() if palette_path is not None else ()
        palette_name = palette_path.name if palette_path is not None else "grayscale fallback"
        self.parallax_info_var.set(
            f"{parallax.width} x {parallax.height} pixels | "
            f"packed {parallax.decoded.packed_size} -> unpacked {parallax.decoded.unpacked_size} bytes | "
            f"palette {palette_name}"
        )
        ppm = self._indexed_ppm(parallax.width, parallax.height, parallax.pixels, palette)
        photo = tk.PhotoImage(data=ppm, format="PPM")
        self._parallax_photo = photo
        self.parallax_canvas.delete("all")
        self.parallax_canvas.create_image(0, 0, anchor="nw", image=photo)
        self.parallax_canvas.configure(scrollregion=(0, 0, parallax.width, parallax.height))
        self.parallax_canvas.xview_moveto(0)
        self.parallax_canvas.yview_moveto(0)

    def _default_parallax_palette_path(self, path: Path) -> Path | None:
        stem = path.stem.lower().split("_", 1)[0]  # p1, p9, pa...
        level_stem = "l" + stem[1:]
        block_stem = level_block_bank_stem(level_stem + "_map.pac")
        candidates = []
        if block_stem is not None:
            candidates.append(self.game_data / f"{block_stem}_rgb.rgb")
        candidates.append(self.game_data / "al_rgb.rgb")
        for candidate in candidates:
            if candidate.exists():
                return candidate
        return None

    @staticmethod
    def _indexed_ppm(
        width: int,
        height: int,
        pixels: bytes,
        palette: tuple[tuple[int, int, int], ...],
    ) -> bytes:
        header = f"P6\n{width} {height}\n255\n".encode("ascii")
        if not palette:
            palette = tuple((idx, idx, idx) for idx in range(256))
        rgb = bytearray()
        fallback = (255, 0, 255)
        for value in pixels[:width * height]:
            rgb.extend(palette[value] if value < len(palette) else fallback)
        return header + bytes(rgb)

    @staticmethod
    def _level_map_scale(level_map: LevelMap) -> int:
        return max(1, min(8, 900 // max(level_map.width, 1), 520 // max(level_map.height, 1)))

    @staticmethod
    def _level_cell_color(cell: int) -> tuple[int, int, int]:
        tile = cell & 0x07FF
        if tile == 0:
            return (12, 16, 22)
        base = tile & 0xFF
        r = 36 + (base * 47) % 178
        g = 44 + (base * 67) % 170
        b = 52 + (base * 97) % 162
        if cell & 0x1000:
            r, g, b = min(255, r + 42), min(255, g + 18), max(0, b - 12)
        if cell & 0x2000:
            r, g, b = max(0, r - 18), min(255, g + 45), min(255, b + 12)
        if cell & 0x4000:
            r, g, b = min(255, r + 56), min(255, g + 56), min(255, b + 56)
        return (r, g, b)

    def _level_map_ppm(self, level_map: LevelMap, scale: int) -> bytes:
        width = level_map.width * scale
        height = level_map.height * scale
        header = f"P6\n{width} {height}\n255\n".encode("ascii")
        rows = bytearray()
        for y in range(level_map.height):
            row = bytearray()
            start = y * level_map.width
            for cell in level_map.cells[start:start + level_map.width]:
                row.extend(self._level_cell_color(cell) * scale)
            for _ in range(scale):
                rows.extend(row)
        return header + bytes(rows)

    @staticmethod
    def _level_tile_ppm(level_map: LevelMap, block_bank: BlockBank, palette: tuple[tuple[int, int, int], ...]) -> bytes:
        width = level_map.width * 8
        height = level_map.height * 8
        header = f"P6\n{width} {height}\n255\n".encode("ascii")
        fallback = (255, 0, 255)
        rows = bytearray()
        for map_y in range(level_map.height):
            cell_row = level_map.cells[map_y * level_map.width:(map_y + 1) * level_map.width]
            tile_rows = [bytearray() for _ in range(8)]
            for cell in cell_row:
                tile_id = cell & 0x07FF
                tile = block_bank.tile_pixels(tile_id)
                for y in range(8):
                    out_row = tile_rows[y]
                    for px in tile[y * 8:y * 8 + 8]:
                        out_row.extend(palette[px] if px < len(palette) else fallback)
            for row in tile_rows:
                rows.extend(row)
        return header + bytes(rows)

    def _show_mz(self, path: Path) -> None:
        image = parse_mz(path)
        self._set_text(self.mz_text, "\n".join(header_lines(image)))

    def _show_hex_prefix(self, raw: bytes, limit: int = 512) -> None:
        rows = []
        prefix = raw[:limit]
        for base in range(0, len(prefix), 16):
            chunk = prefix[base:base + 16]
            hex_part = " ".join(f"{b:02X}" for b in chunk)
            text_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            rows.append(f"{base:04X}: {hex_part:<47}  {text_part}")
        if len(raw) > limit:
            rows.append(f"… {len(raw) - limit} more bytes")
        self._set_text(self.hex_text, "\n".join(rows))

    def _clear_palette(self) -> None:
        self.palette_canvas.delete("all")

    def _clear_jam(self) -> None:
        self.jam_canvas.delete("all")
        self._jam_photo = None

    def _clear_table(self) -> None:
        self.table_tree.delete(*self.table_tree.get_children())

    def _clear_sprite(self) -> None:
        self.sprite_tree.delete(*self.sprite_tree.get_children())
        self.sprite_canvas.delete("all")
        self._sprite_sheet = None
        self._sprite_current_frame = 0
        self._sprite_photo = None
        self._sprite_palette_options.clear()
        self.sprite_palette_combo.configure(values=(), state=tk.DISABLED)
        self.sprite_palette_var.set("")
        self._set_text(self.sprite_info, "")

    def _clear_pac(self) -> None:
        self._set_text(self.pac_text, "")

    def _clear_level_map(self) -> None:
        self.level_map_info_var.set("")
        self.level_map_canvas.delete("all")
        self._level_map_photo = None

    def _clear_parallax(self) -> None:
        self.parallax_info_var.set("")
        self.parallax_canvas.delete("all")
        self._parallax_photo = None

    def _clear_mz(self) -> None:
        self._set_text(self.mz_text, "")

    @staticmethod
    def _set_text(widget: tk.Text, text: str) -> None:
        widget.configure(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        widget.insert(tk.END, text)
        widget.configure(state=tk.DISABLED)


def main() -> None:
    parser = argparse.ArgumentParser(description="Aladdin DOS editor / graphics viewer bootstrap")
    parser.add_argument("--game-data", type=Path, default=Path("game_data"), help="Path to installed Aladdin DOS game data")
    args = parser.parse_args()
    game_data = args.game_data.resolve()
    if not game_data.is_dir():
        raise SystemExit(f"Game-data directory not found: {game_data}")
    app = AladdinBootstrapApp(game_data)
    app.mainloop()


if __name__ == "__main__":
    main()
