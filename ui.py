"""Native dashboard for the OBS companion. UI status comes from worker events."""
from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk

from app_paths import ROOT, VERSION
from hotkey import ACTION_TITLES

BG = '#111419'
PANEL = '#1c2129'
SIDE = '#15191f'
LINE = '#343c48'
TEXT = '#edf0f5'
MUTED = '#a2adbc'
ORANGE = '#ff982e'
GREEN = '#83dfb3'


@dataclass
class DashboardState:
    obs: str = 'Disconnected'
    vertical: str = 'Not connected'
    voice: str = 'Not listening'
    last: str = 'No clips yet'
    last_detail: str = 'Confirmed saves appear here'

    def event(self, kind, value):
        if kind == 'connected':
            self.obs = 'Connected' if value else 'Disconnected'
            if not value:
                self.vertical = 'Not connected'
                self.voice = 'Not listening'
        elif kind == 'log':
            if value.startswith('VERTICAL READY:'):
                self.vertical = 'Ready'
            elif value.startswith('VERTICAL OFF:'):
                self.vertical = 'Unavailable'
            elif value.startswith('Listening to '):
                self.voice = 'Listening'
            elif value.startswith('VOICE OFF:'):
                self.voice = 'Unavailable'
        elif kind == 'saved':
            self.last = 'Horizontal saved'
            self.last_detail = 'OBS confirmed the replay file'
        elif kind == 'vertical_saved':
            self.last = 'Vertical saved'
            self.last_detail = 'Aitum confirmed Backtrack; check its folder'


def theme(app):
    app.configure(background=BG)
    app.option_add('*Toplevel.background', BG)
    style = ttk.Style(app)
    style.theme_use('clam')
    style.configure('.', background=BG, foreground=TEXT, font=('Segoe UI', 10))
    style.configure('TFrame', background=BG)
    style.configure('Panel.TFrame', background=PANEL)
    style.configure('TLabel', background=BG, foreground=TEXT)
    style.configure('Muted.TLabel', foreground=MUTED)
    style.configure('Panel.TLabel', background=PANEL)
    style.configure('PanelMuted.TLabel', background=PANEL, foreground=MUTED)
    style.configure('Value.TLabel', background=PANEL, font=('Segoe UI', 16, 'bold'))
    style.configure('Title.TLabel', font=('Segoe UI', 23, 'bold'))
    style.configure('TButton', background='#29313d', foreground=TEXT, borderwidth=0, padding=(13, 10))
    style.map('TButton', background=[('active', '#3b4554'), ('disabled', '#222831')],
              foreground=[('disabled', '#758090')])
    style.configure('Accent.TButton', background=ORANGE, foreground='#201408', font=('Segoe UI', 10, 'bold'))
    style.map('Accent.TButton', background=[('active', '#ffb35d'), ('disabled', '#59432d')],
              foreground=[('disabled', '#b09a81')])
    style.configure('TEntry', fieldbackground='#11161d', foreground=TEXT, bordercolor=LINE, padding=8,
                    insertcolor=TEXT, lightcolor=LINE, darkcolor=LINE)
    style.configure('TCombobox', fieldbackground='#11161d', foreground=TEXT, padding=7,
                    arrowcolor=TEXT, bordercolor=LINE)
    style.map('TCombobox', fieldbackground=[('readonly', '#11161d')], foreground=[('readonly', TEXT)],
              selectbackground=[('readonly', '#344254')], selectforeground=[('readonly', TEXT)])
    style.configure('TCheckbutton', padding=(0, 7), indicatorbackground='#303a47', indicatorforeground=ORANGE)
    style.map('TCheckbutton', background=[('active', BG)])
    style.configure('TLabelframe', background=BG, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE)
    style.configure('TNotebook', background=BG, borderwidth=0)
    style.configure('TNotebook.Tab', background=PANEL, foreground=MUTED, padding=(18, 10))
    style.map('TNotebook.Tab', background=[('selected', '#573a1e')], foreground=[('selected', TEXT)])
    style.configure('TLabelframe.Label', background=BG, foreground=ORANGE)
    style.configure('Vertical.TScrollbar', background='#343d49', troughcolor=BG, borderwidth=0,
                    arrowcolor=MUTED)
    app.option_add('*TCombobox*Listbox.background', PANEL)
    app.option_add('*TCombobox*Listbox.foreground', TEXT)
    app.option_add('*TCombobox*Listbox.selectBackground', '#38465a')


class DashboardUI:
    def __init__(self, app):
        self.app = a = app
        self.state = DashboardState()
        self.views, self.nav, self.canvases = {}, {}, {}
        self.entries = {}
        theme(a)
        a.geometry('1240x870')
        a.minsize(1080, 700)
        shell = ttk.Frame(a)
        shell.pack(fill='both', expand=True)
        sidebar = tk.Frame(shell, bg=SIDE, width=190)
        sidebar.pack(side='left', fill='y')
        sidebar.pack_propagate(False)
        brand = tk.Frame(sidebar, bg=SIDE)
        brand.pack(fill='x', padx=18, pady=(25, 28))
        try:
            with Image.open(ROOT / 'assets/profile_logo.png') as image:
                self.logo = ImageTk.PhotoImage(image.resize((54, 54)))
            tk.Label(brand, image=self.logo, bg=SIDE).pack(side='left', padx=(0, 10))
        except OSError:
            pass
        tk.Label(brand, text='RAD DAD\nCLIP BOT', bg=SIDE, fg=TEXT, justify='left',
                 font=('Segoe UI', 12, 'bold')).pack(side='left')
        tk.Label(sidebar, text='WORKSPACE', bg=SIDE, fg=MUTED, font=('Segoe UI', 8, 'bold')).pack(anchor='w', padx=23)
        for key, title in [('dashboard', 'Dashboard'), ('connection', 'Connection'),
                           ('shortcuts', 'Stream Deck'), ('triggers', 'Screen triggers'), ('activity', 'Activity')]:
            button = tk.Button(sidebar, text=title, anchor='w', padx=16, pady=12, bg=SIDE, fg=MUTED,
                               activebackground='#332a20', activeforeground=ORANGE, relief='flat',
                               borderwidth=0, highlightthickness=0, cursor='hand2', font=('Segoe UI', 11),
                               command=lambda name=key: self.show(name))
            button.pack(fill='x', padx=10, pady=3)
            self.nav[key] = button
        tk.Label(sidebar, text=f'RAD DAD OG  /  {VERSION}', bg=SIDE, fg=MUTED,
                 font=('Segoe UI', 8)).pack(side='bottom', anchor='w', padx=22, pady=20)
        tk.Label(sidebar, text='Be excellent\nto each other.', bg=SIDE, fg=MUTED, justify='left',
                 font=('Segoe UI', 10)).pack(side='bottom', anchor='w', padx=22, pady=12)
        body = ttk.Frame(shell)
        body.pack(side='left', fill='both', expand=True)
        bar = ttk.Frame(body, padding=(26, 15))
        bar.pack(fill='x')
        a.status = tk.StringVar(value='Disconnected')
        ttk.Label(bar, textvariable=a.status, style='Muted.TLabel', wraplength=530).pack(side='left')
        a.stop_button = ttk.Button(bar, text='Disconnect', command=a.stop_bot, state='disabled')
        a.stop_button.pack(side='right')
        a.start_button = ttk.Button(bar, text='Connect to OBS', command=a.start_bot, style='Accent.TButton')
        a.start_button.pack(side='right', padx=8)
        self.content = ttk.Frame(body)
        self.content.pack(fill='both', expand=True)
        self.variables()
        self.dashboard(self.page('dashboard', 'Clip dashboard', 'Save the moments worth replaying.'))
        self.connection(self.page('connection', 'Connection & preferences', 'Your OBS connection, capture and voice settings.'))
        self.shortcuts(self.page('shortcuts', 'Stream Deck & hotkeys', 'Match each Stream Deck key to its shortcut here.'))
        self.triggers(self.page('triggers', 'Screen triggers', 'Teach a banner or medal to watch for in OBS.'))
        self.activity(self.page('activity', 'Activity', 'Clip confirmations and connection issues, all in one place.'))
        a.last_file = None
        a.bind('<MouseWheel>', self.scroll, add='+')
        a.bind('<Button-4>', lambda e: self.scroll(e, -1), add='+')
        a.bind('<Button-5>', lambda e: self.scroll(e, 1), add='+')
        self.show('dashboard')
        self.render()

    def variables(self):
        a = self.app
        for name in ['host', 'port', 'source', 'phrase', 'potg_delay', 'vertical_width', 'vertical_height']:
            setattr(a, name, tk.StringVar(value=str(a.config[name])))
        a.password = tk.StringVar()
        a.device = tk.StringVar(value=a.config['device_name'] or 'Default input')
        for attr, setting in [('start_replay', 'start_replay'), ('vertical_enabled', 'vertical'),
                              ('remember_password', 'remember_password'), ('auto_connect', 'auto_connect'),
                              ('auto_update', 'auto_update'), ('hotkey_enabled', 'hotkey'), ('voice_enabled', 'voice')]:
            setattr(a, attr, tk.BooleanVar(value=a.config[setting]))
        a.hotkey_vars = {key: tk.StringVar(value=value) for key, value in a.config['hotkeys'].items()}
        a.hotkey_status = {key: tk.StringVar(value='Connect to activate') for key in a.hotkey_vars}
        a.hotkey_notice = tk.StringVar(value='Capture or type a shortcut, then Apply hotkeys. Match it in Stream Deck.')
        a.scores = tk.StringVar(value='Screen matches will appear here.')

    def page(self, key, title, subtitle):
        frame = ttk.Frame(self.content)
        canvas = tk.Canvas(frame, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(frame, orient='vertical', command=canvas.yview)
        scrollbar.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)
        canvas.configure(yscrollcommand=scrollbar.set)
        inner = ttk.Frame(canvas, padding=(26, 15, 26, 28))
        item = canvas.create_window(0, 0, window=inner, anchor='nw')
        inner.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(item, width=e.width))
        ttk.Label(inner, text=title, style='Title.TLabel').pack(anchor='w')
        ttk.Label(inner, text=subtitle, style='Muted.TLabel', wraplength=790).pack(anchor='w', pady=(5, 18))
        self.views[key], self.canvases[key] = frame, canvas
        return inner

    def show(self, key):
        for frame in self.views.values():
            frame.pack_forget()
        self.views[key].pack(fill='both', expand=True)
        self.current = key
        self.app.form_canvas = self.canvases[key]
        for name, button in self.nav.items():
            button.configure(bg='#35291c' if name == key else SIDE,
                             fg=ORANGE if name == key else MUTED)

    def scroll(self, event, step=None):
        if event.widget.winfo_toplevel() is not self.app:
            return
        if isinstance(event.widget, (tk.Text, tk.Listbox, ttk.Combobox)):
            return
        canvas = self.canvases[self.current]
        if canvas.bbox('all') and canvas.bbox('all')[3] > canvas.winfo_height():
            canvas.yview_scroll(step if step is not None else (-1 if event.delta > 0 else 1) *
                                max(1, abs(int(event.delta / 120))), 'units')

    @staticmethod
    def panel(parent, title):
        frame = ttk.Frame(parent, style='Panel.TFrame', padding=18)
        frame.pack(fill='x', pady=(0, 14))
        ttk.Label(frame, text=title, style='Panel.TLabel', font=('Segoe UI', 12, 'bold')).pack(anchor='w', pady=(0, 14))
        return frame

    @staticmethod
    def field(parent, label, variable, width=30, show=None):
        row = ttk.Frame(parent)
        row.pack(fill='x', pady=5)
        ttk.Label(row, text=label, width=24).pack(side='left')
        entry = ttk.Entry(row, textvariable=variable, width=width, show=show or '')
        entry.pack(side='left', fill='x', expand=True)
        return entry

    @staticmethod
    def note(parent, text):
        ttk.Label(parent, text=text, style='Muted.TLabel', wraplength=760).pack(anchor='w', pady=(7, 15))

    def dashboard(self, parent):
        a = self.app
        stats = ttk.Frame(parent)
        stats.pack(fill='x', pady=(0, 22))
        self.values, self.details, self.value_labels = {}, {}, {}
        self.key_hints = {key: tk.StringVar(value=value) for key, value in a.config['hotkeys'].items()}
        for column, (name, label) in enumerate([('obs', 'OBS CONNECTION'), ('vertical', 'VERTICAL BACKTRACK'),
                                               ('voice', 'VOICE COMMAND'), ('last', 'LAST CLIP')]):
            stats.columnconfigure(column, weight=1, uniform='status')
            card = ttk.Frame(stats, style='Panel.TFrame', padding=12)
            card.grid(row=0, column=column, sticky='nsew', padx=(0 if column == 0 else 7, 0))
            ttk.Label(card, text=label, style='PanelMuted.TLabel', font=('Segoe UI', 8, 'bold')).pack(anchor='w')
            var = self.values[name] = tk.StringVar()
            self.value_labels[name] = ttk.Label(card, textvariable=var, style='Value.TLabel', wraplength=185)
            self.value_labels[name].pack(anchor='w', pady=(8, 6))
            detail = self.details[name] = tk.StringVar()
            ttk.Label(card, textvariable=detail, style='PanelMuted.TLabel', wraplength=185,
                      font=('Segoe UI', 8)).pack(anchor='w')
        ttk.Label(parent, text='Catch the moment', font=('Segoe UI', 13, 'bold')).pack(anchor='w', pady=(0, 12))
        actions = ttk.Frame(parent)
        actions.pack(fill='x', pady=(0, 20))
        for col, (key, title, detail, button_text, command) in enumerate([
            ('clip', 'Clip', 'Save your latest moment now.', 'Clip now', a.clip),
            ('potg', 'Play of the Game', 'Press at the replay title.', 'Queue best play', lambda: a.special_clip('potg')),
            ('victory', 'Victory Royale', 'Keep the win. Save immediately.', 'Clip the victory', lambda: a.special_clip('victory'))]):
            actions.columnconfigure(col, weight=1, uniform='actions')
            card = ttk.Frame(actions, padding=15, style='Panel.TFrame')
            card.grid(row=0, column=col, sticky='nsew', padx=(0 if col == 0 else 9, 0))
            ttk.Label(card, textvariable=self.key_hints[key], style='PanelMuted.TLabel',
                      font=('Consolas', 9)).pack(anchor='w', pady=(0, 12))
            ttk.Label(card, text=title, style='Panel.TLabel', font=('Segoe UI', 16, 'bold')).pack(anchor='w')
            ttk.Label(card, text=detail, style='PanelMuted.TLabel', wraplength=220).pack(anchor='w', pady=(8, 8))
            if key == 'potg':
                self.delay_hint = tk.StringVar()
                ttk.Label(card, textvariable=self.delay_hint, style='PanelMuted.TLabel').pack(anchor='w')
            else:
                ttk.Label(card, text='Save both enabled layouts', style='PanelMuted.TLabel').pack(anchor='w')
            button = ttk.Button(card, text=button_text, command=command, state='disabled',
                                style='Accent.TButton' if key == 'clip' else 'TButton')
            button.pack(fill='x', pady=(14, 0))
            setattr(a, {'clip': 'clip_button', 'potg': 'potg_button', 'victory': 'victory_button'}[key], button)
        self.render_delay()
        lower = ttk.Frame(parent)
        lower.pack(fill='x')
        lower.columnconfigure(0, weight=3)
        lower.columnconfigure(1, weight=2)
        activity = ttk.Frame(lower, style='Panel.TFrame', padding=18)
        activity.grid(row=0, column=0, sticky='nsew', padx=(0, 12))
        ttk.Label(activity, text='Recent activity', style='Panel.TLabel', font=('Segoe UI', 12, 'bold')).pack(anchor='w')
        self.recent = tk.Text(activity, height=4, bg=PANEL, fg=MUTED, relief='flat', wrap='word',
                              font=('Segoe UI', 9), state='disabled', padx=0, pady=8, highlightthickness=0)
        self.recent.pack(fill='both', expand=True)
        ttk.Button(activity, text='View all activity', command=lambda: self.show('activity')).pack(anchor='w')
        deck = ttk.Frame(lower, style='Panel.TFrame', padding=18)
        deck.grid(row=0, column=1, sticky='nsew')
        ttk.Label(deck, text='Your Stream Deck XL', style='Panel.TLabel', font=('Segoe UI', 12, 'bold')).pack(anchor='w')
        self.deck = tk.Canvas(deck, bg=PANEL, height=146, highlightthickness=0)
        self.deck.pack(fill='x', pady=12)
        self.deck.bind('<Configure>', lambda e: self.draw_deck())
        self.deck.bind('<Button-1>', self.deck_click)
        ttk.Label(deck, text='Bottom-left: POTG · WIN · CLIP · TEACH', style='PanelMuted.TLabel',
                  font=('Segoe UI', 8)).pack(anchor='w')
        ttk.Button(deck, text='Edit keys', command=lambda: self.show('shortcuts')).pack(anchor='w', pady=(10, 0))
        row = ttk.Frame(parent)
        row.pack(fill='x', pady=(18, 0))
        ttk.Button(row, text='Open horizontal folder', command=a.open_folder).pack(side='left')
        ttk.Button(row, text='Open setup guide', command=a.open_setup).pack(side='left', padx=8)
        ttk.Button(row, text='Save settings', command=a.save_settings).pack(side='right')

    def render_delay(self):
        config = self.app.engine.config if self.app.engine and self.app.engine.is_alive() and self.app.connected else self.app.config
        self.delay_hint.set(f"Wait {config['potg_delay']} seconds, then save")

    def draw_deck(self):
        c = self.deck
        c.delete('all')
        self.deck_hits = []
        size = min(31, max(18, (c.winfo_width() - 21) / 8))
        step = size + 3
        for row in range(4):
            for col in range(8):
                active = row == 3 and col < 4
                x, y = col * step, row * step
                c.create_rectangle(x, y, x+size, y+size, fill='#573a1e' if active else '#262d37',
                                   outline=ORANGE if active else LINE)
                if active:
                    action, label = [('potg', 'POTG'), ('victory', 'WIN'), ('clip', 'CLIP'), ('teach', 'TEACH')][col]
                    c.create_text(x+size/2, y+size/2, text=label, fill='#ffd6a3', font=('Segoe UI', 6, 'bold'))
                    self.deck_hits.append((x, y, x+size, y+size, action))
        c.configure(height=4*step)

    def deck_click(self, event):
        for x1, y1, x2, y2, action in self.deck_hits:
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                self.show('shortcuts')
                self.entries[action].focus_set()
                self.entries[action].selection_range(0, 'end')

    def connection(self, parent):
        a = self.app
        group = ttk.LabelFrame(parent, text='OBS server', padding=18)
        group.pack(fill='x', pady=(0, 18))
        self.field(group, 'Server address', a.host)
        self.field(group, 'Port', a.port, 8)
        self.field(group, 'WebSocket password', a.password, show='•')
        for text, variable in [('Remember password for this Windows account', a.remember_password),
                               ('Connect automatically and retry when OBS is ready', a.auto_connect),
                               ('Download updates; install after closing the bot', a.auto_update)]:
            ttk.Checkbutton(group, text=text, variable=variable).pack(anchor='w')
        row = ttk.Frame(group); row.pack(fill='x', pady=(8, 0))
        for text, command in [('Save preferences', a.save_settings), ('Forget password', a.forget_password),
                              ('Check for updates', a.check_updates), ('Import old settings…', a.import_settings)]:
            ttk.Button(row, text=text, command=command).pack(side='left', padx=(0, 6))
        group = ttk.LabelFrame(parent, text='Replay capture', padding=18)
        group.pack(fill='x', pady=(0, 18))
        ttk.Checkbutton(group, text='Start Replay Buffer / Backtrack if stopped', variable=a.start_replay).pack(anchor='w')
        ttk.Checkbutton(group, text='Also clip Aitum Vertical (Backtrack)', variable=a.vertical_enabled).pack(anchor='w')
        self.field(group, 'Vertical width', a.vertical_width, 8)
        self.field(group, 'Vertical height', a.vertical_height, 8)
        self.field(group, 'POTG delay (seconds)', a.potg_delay, 8)
        self.note(group, 'Clip length is set in OBS Replay Buffer and Aitum Backtrack. Restart buffers after changing it. Save and reconnect after changing capture or voice settings.')
        group = ttk.LabelFrame(parent, text='Voice command', padding=18)
        group.pack(fill='x', pady=(0, 18))
        ttk.Checkbutton(group, text='Enable microphone', variable=a.voice_enabled).pack(anchor='w')
        a.device_combo = ttk.Combobox(group, textvariable=a.device, state='readonly', width=58)
        a.device_combo.pack(fill='x', pady=8)
        ttk.Button(group, text='Refresh inputs', command=a.refresh_microphones).pack(anchor='w')
        self.field(group, 'Spoken command', a.phrase)
        ttk.Button(parent, text='Save preferences', command=a.save_settings, style='Accent.TButton').pack(anchor='e')

    def shortcuts(self, parent):
        a = self.app
        ttk.Checkbutton(parent, text='Enable global hotkeys while connected', variable=a.hotkey_enabled).pack(anchor='w', pady=(0, 14))
        for action in ['potg', 'victory', 'clip', 'teach']:
            card = self.panel(parent, ACTION_TITLES[action])
            row = ttk.Frame(card, style='Panel.TFrame'); row.pack(fill='x')
            entry = ttk.Entry(row, textvariable=a.hotkey_vars[action], width=27)
            entry.pack(side='left', fill='x', expand=True)
            self.entries[action] = entry
            ttk.Button(row, text='Capture…', command=lambda key=action: a.capture_hotkey(key)).pack(side='left', padx=10)
            ttk.Label(card, textvariable=a.hotkey_status[action], style='PanelMuted.TLabel').pack(anchor='w', pady=(9, 0))
        row = ttk.Frame(parent); row.pack(fill='x', pady=8)
        ttk.Button(row, text='Reset defaults', command=a.reset_hotkeys).pack(side='left')
        ttk.Button(row, text='Apply hotkeys', command=a.apply_hotkeys, style='Accent.TButton').pack(side='right')
        self.note(parent, 'XL bottom-left row: POTG, WIN, CLIP, TEACH. This is a mapping guide; set each button in the Stream Deck app using System → Hotkey. For Teach, open the dropdown → F-keys → F13 (or match your saved shortcut). F10/F11 can trigger COD mute bindings; clear those bindings or change the shortcuts in both apps.')
        ttk.Label(parent, textvariable=a.hotkey_notice, wraplength=760, style='Muted.TLabel').pack(anchor='w')

    def triggers(self, parent):
        a = self.app
        ttk.Label(parent, text='OBS source / scene (blank uses the current program scene)').pack(anchor='w')
        a.source_combo = ttk.Combobox(parent, textvariable=a.source, width=50)
        a.source_combo.pack(fill='x', pady=(8, 12))
        a.teach_button = ttk.Button(parent, text='Capture training draft', command=a.snapshot,
                                    state='disabled', style='Accent.TButton')
        a.teach_button.pack(anchor='w', pady=(0, 16))
        self.note(parent, 'Press Teach / F13 during gameplay to quietly save a full OBS frame as a draft. Later, select the draft and Edit, draw the graphic and watch area, then Save & activate. Drafts never trigger clips. Active triggers can be edited or moved back to drafts. Save and reconnect after changing the watched source.')
        a.training_tabs = ttk.Notebook(parent)
        a.training_tabs.pack(fill='x', pady=(0, 12))
        for attr, title in [('draft_list', 'Drafts'), ('trigger_list', 'Active')]:
            page = ttk.Frame(a.training_tabs)
            a.training_tabs.add(page, text=title)
            holder = ttk.Frame(page)
            holder.pack(fill='x')
            widget = tk.Listbox(holder, height=8, bg=PANEL, fg=TEXT, selectbackground='#573a1e',
                                selectforeground=TEXT, exportselection=False, relief='flat',
                                font=('Segoe UI', 10), highlightthickness=1, highlightbackground=LINE)
            scrollbar = ttk.Scrollbar(holder, command=widget.yview)
            scrollbar.pack(side='right', fill='y')
            widget.pack(side='left', fill='x', expand=True)
            widget.configure(yscrollcommand=scrollbar.set)
            widget.bind('<Double-Button-1>', lambda event: a.edit_training())
            setattr(a, attr, widget)
        buttons = ttk.Frame(parent)
        buttons.pack(fill='x', pady=8)
        for label, command in [('Edit selected', a.edit_training), ('Activate selected', a.activate_training),
                               ('Move to drafts', lambda: a.activate_training(False)), ('Remove selected', a.remove_rule)]:
            ttk.Button(buttons, text=label, command=command).pack(side='left', padx=(0, 8))
        ttk.Label(parent, textvariable=a.scores, style='Muted.TLabel', wraplength=760).pack(anchor='w', pady=16)
        a.refresh_rules()

    def activity(self, parent):
        a = self.app
        toolbar = ttk.Frame(parent); toolbar.pack(fill='x', pady=(0, 12))
        ttk.Button(toolbar, text='Copy log', command=self.copy_log).pack(side='left')
        ttk.Button(toolbar, text='Open horizontal folder', command=a.open_folder).pack(side='left', padx=8)
        holder = ttk.Frame(parent); holder.pack(fill='both', expand=True)
        a.logs = tk.Text(holder, height=23, wrap='word', state='disabled', font=('Consolas', 10),
                         bg=PANEL, fg=TEXT, insertbackground=TEXT, relief='flat', padx=15, pady=15)
        bar = ttk.Scrollbar(holder, command=a.logs.yview)
        bar.pack(side='right', fill='y')
        a.logs.pack(side='left', fill='both', expand=True)
        a.logs.configure(yscrollcommand=bar.set)
        self.note(parent, 'Logs can contain local paths and source names. Review them before sharing.')

    def copy_log(self):
        a = self.app
        a.clipboard_clear()
        a.clipboard_append(a.logs.get('1.0', 'end-1c'))

    def log(self, text):
        self.state.event('log', text)
        self.recent.configure(state='normal')
        self.recent.insert('end', text + '\n\n')
        if int(self.recent.index('end-1c').split('.')[0]) > 30:
            self.recent.delete('1.0', '7.0')
        self.recent.see('end')
        self.recent.configure(state='disabled')
        self.render()

    def event(self, kind, value):
        self.state.event(kind, value)
        self.render()

    def render(self):
        a = self.app
        for name, var in self.values.items():
            value = getattr(self.state, name)
            if name == 'vertical' and not a.config['vertical']:
                value = 'Disabled'
            if name == 'voice' and not a.config['voice']:
                value = 'Disabled'
            var.set(value)
            self.value_labels[name].configure(foreground=GREEN if value in ('Connected', 'Ready', 'Listening', 'Horizontal saved', 'Vertical saved') else ORANGE if value == 'Unavailable' else TEXT)
        self.details['obs'].set(f"{a.config['host']} · Port {a.config['port']}")
        self.details['vertical'].set(f"{a.config['vertical_width']} × {a.config['vertical_height']} · Aitum")
        self.details['voice'].set(a.config['phrase'])
        self.details['last'].set(self.state.last_detail)
        for key, hint in self.key_hints.items():
            hint.set(a.config['hotkeys'][key])
        self.render_delay()


def smoke_test(screenshot_dir=None):
    """Exercise the complete real Tk app without OBS, downloads or microphone access."""
    import tempfile
    from pathlib import Path
    from unittest.mock import patch
    import numpy as np
    import app as bot

    with tempfile.TemporaryDirectory(prefix='rad-dad-ui-test-') as directory, \
            patch.object(bot, 'DATA', Path(directory)), \
            patch.object(bot.App, 'refresh_microphones'), \
            patch.object(bot.App, 'prepare_voice_model'), \
            patch.object(bot.App, 'auto_connect_tick'), \
            patch.object(bot.App, 'check_updates'):
        window = bot.App()
        errors = []
        window.report_callback_exception = lambda *args: errors.append(args)
        try:
            window.update()
            assert window.ui.values['obs'].get() == 'Disconnected'
            assert window.clip_button.instate(['disabled'])
            assert set(window.hotkey_vars) == {'clip', 'potg', 'victory', 'teach'}
            for page in window.ui.views:
                window.ui.show(page)
                window.update()
                assert window.ui.views[page].winfo_ismapped()
            window.ui.show('dashboard')
            window.geometry('1080x700')
            window.update()
            assert window.ui.canvases['dashboard'].bbox('all')[2] <= window.ui.canvases['dashboard'].winfo_width() + 2
            window.geometry('1240x870')
            window.update()
            if screenshot_dir:
                from PIL import ImageGrab
                output = Path(screenshot_dir)
                output.mkdir(parents=True, exist_ok=True)
                for page in ['dashboard', 'connection', 'shortcuts']:
                    window.ui.show(page)
                    window.update()
                    ImageGrab.grab(xdisplay=window.winfo_screen()).crop((window.winfo_rootx(), window.winfo_rooty(),
                        window.winfo_rootx()+window.winfo_width(), window.winfo_rooty()+window.winfo_height())).save(output / (page+'.png'))
            window.events.put(('connected', True))
            window.events.put(('log', 'VERTICAL READY: synthetic Aitum'))
            window.events.put(('log', 'Listening to synthetic microphone'))
            window.poll()
            window.update()
            assert window.ui.values['obs'].get() == 'Connected'
            assert window.ui.values['vertical'].get() == 'Ready'
            assert window.ui.values['voice'].get() == 'Listening'
            assert window.ui.values['last'].get() == 'No clips yet'
            assert window.clip_button.instate(['!disabled'])
            window.events.put(('saved', str(Path(directory) / 'synthetic.mp4')))
            window.poll()
            assert window.ui.values['last'].get() == 'Horizontal saved'
            window.events.put(('vertical_saved', '1080x1920'))
            window.poll()
            assert window.ui.values['last'].get() == 'Vertical saved'
            window.ui.copy_log()
            assert 'VERTICAL READY' in window.clipboard_get()
            window.hotkey_vars['teach'].set('F14')
            assert window.apply_hotkeys()
            assert window.config['hotkeys']['teach'] == 'F14'
            window.ui.show('triggers')
            frame = np.random.default_rng(9).integers(0,255,(180,320,3),dtype=np.uint8)
            entry = window.show_teach_window(frame, 'Synthetic source')
            window.update()
            assert window.teach_window is None  # Capturing must never open or focus an editor.
            assert window.trainings.get(entry['id'])['state'] == 'draft'
            window.training_tabs.select(0)
            window.draft_list.selection_set(0)
            window.edit_training()
            window.update()
            assert window.teach_window.winfo_exists()
            window.teach_window.name.set('Named draft before selecting a graphic')
            window.teach_window.save(False)
            assert window.trainings.get(entry['id'])['rule'] is None
            assert window.trainings.get(entry['id'])['name'] == 'Named draft before selecting a graphic'
            window.draft_list.selection_set(0)
            window.edit_training()
            window.update()
            from types import SimpleNamespace
            teacher = window.teach_window
            def draw(mode, start, end):
                teacher.selection_mode.set(mode)
                teacher.begin(SimpleNamespace(x=round(start[0]*teacher.scale), y=round(start[1]*teacher.scale)))
                teacher.finish_selection(SimpleNamespace(x=round(end[0]*teacher.scale), y=round(end[1]*teacher.scale)))
            draw('graphic', (20,20), (60,44))
            draw('watch', (100,20), (230,110))
            assert teacher.canvas_roi(teacher.rectangle) == [20,20,40,24]
            assert teacher.canvas_roi(teacher.search_rectangle) == [100,20,130,90]
            teacher.reset_watch_area()
            assert teacher.search_rectangle is None
            draw('watch', (230,110), (100,20))
            teacher.name.set('Synthetic kill notification')
            teacher.save(False)
            assert window.teach_window is None
            assert window.trainings.active_rules() == []
            window.training_tabs.select(0)
            window.draft_list.selection_set(0)
            window.activate_training()
            assert window.trainings.active_rules()[0]['search_roi'] == [100,20,130,90]
            assert window.config['rules'][0]['roi'] == [20,20,40,24]
            assert 'watch [100, 20, 130, 90]' in window.trigger_list.get(0)
            window.training_tabs.select(1)
            window.trigger_list.selection_set(0)
            window.edit_training()
            window.update()
            assert window.teach_window.name.get() == 'Synthetic kill notification'
            assert window.teach_window.canvas_roi(window.teach_window.search_rectangle) == [100,20,130,90]
            window.teach_window.name.set('Edited active notification')
            window.teach_window.delay.set('3')
            window.teach_window.save(True)
            assert window.trainings.active_rules()[0]['name'] == 'Edited active notification'
            assert window.trainings.active_rules()[0]['delay'] == 3
            window.trigger_list.selection_set(0)
            window.activate_training(False)
            assert not window.trainings.active_rules()
            assert window.draft_list.size() == 1
            # Legacy active triggers have a crop but no full frame; keep them editable too.
            legacy_rule = window.trainings.get(entry['id'])['rule']
            window.trainings.import_active([legacy_rule])
            window.training_changed('Synthetic legacy migration')
            window.training_tabs.select(1)
            window.trigger_list.selection_set(0)
            window.edit_training()
            window.update()
            assert window.teach_window.legacy_bounds == [20,20,40,24]
            window.teach_window.delay.set('4')
            window.teach_window.save(True)
            assert window.trainings.active_rules()[0]['delay'] == 4
            window.training_tabs.select(0)
            if screenshot_dir:
                window.update()
                ImageGrab.grab(xdisplay=window.winfo_screen()).crop((window.winfo_rootx(), window.winfo_rooty(),
                    window.winfo_rootx()+window.winfo_width(), window.winfo_rooty()+window.winfo_height())).save(output / 'draft-training.png')
            window.events.put(('connected', False))
            window.poll()
            assert window.ui.values['vertical'].get() == 'Not connected'
            assert window.ui.values['voice'].get() == 'Not listening'
            assert window.clip_button.instate(['disabled'])
            assert not errors, errors
        finally:
            for callback in window.tk.call('after', 'info'):
                window.after_cancel(callback)
            window.destroy()
    return True
