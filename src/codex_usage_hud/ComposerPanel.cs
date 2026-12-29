// Owned Windows control for an unmodified Store installation of Codex.
// The host validates Desktop and sends display data, never credentials.
using System;
using System.ComponentModel;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Automation;
using System.Windows.Forms;

internal sealed class ComposerPanel : Form
{
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out Box rect);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out int pid);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, int how);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point p);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr hwnd, IntPtr after,
        int x, int y, int width, int height, uint flags);
    [DllImport("user32.dll")] static extern IntPtr GetDC(IntPtr h);
    [DllImport("user32.dll")] static extern int ReleaseDC(IntPtr h, IntPtr dc);
    [DllImport("gdi32.dll")] static extern uint GetPixel(IntPtr dc, int x, int y);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr value);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern int GetPackageFamilyName(IntPtr process, ref uint length, StringBuilder family);

    [StructLayout(LayoutKind.Sequential)]
    struct Box { public int Left, Top, Right, Bottom; }
    sealed class OwnerHandle : IWin32Window {
        public IntPtr Handle { get; set; }
    }
    sealed class Slot {
        public IntPtr Owner;
        public Box Frame;
        public Rectangle Bounds;
        public long Updated;
    }
    readonly Process desktop;
    readonly Stopwatch clock = Stopwatch.StartNew();
    readonly Button label = new Button();
    readonly Button gear = new Button();
    readonly ToolTip hint = new ToolTip();
    readonly ContextMenuStrip menu = new ContextMenuStrip();
    readonly System.Windows.Forms.Timer tick = new System.Windows.Forms.Timer();
    volatile Slot slot;
    volatile bool stopping;
    IntPtr owner;
    string[] state;
    bool compact;
    ClickIntent pressed;

    internal sealed class ClickIntent {
        public readonly string Nonce, ActionName;
        readonly IntPtr host;
        readonly Rectangle position;
        public ClickIntent(string nonce, string action, IntPtr owner, Rectangle bounds) {
            Nonce = nonce; ActionName = action; host = owner; position = bounds;
        }
        public bool Matches(string current, IntPtr window, Rectangle bounds) {
            return Nonce == current && host == window && position == bounds;
        }
    }

    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams {
        get {
            var p = base.CreateParams;
            p.ExStyle |= 0x08000000 | 0x80; // NOACTIVATE | TOOLWINDOW
            return p;
        }
    }

    ComposerPanel(Process process) {
        desktop = process;
        AutoScaleMode = AutoScaleMode.None;
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.Manual;
        ShowInTaskbar = false;
        DoubleBuffered = true;
        AccessibleName = "Токенплан";
        foreach (var b in new[] {label, gear}) {
            b.UseVisualStyleBackColor = false;
            b.FlatStyle = FlatStyle.Flat;
            b.FlatAppearance.BorderSize = 0;
            b.TabStop = false;
            b.UseMnemonic = false;
            b.Padding = Padding.Empty;
            b.Margin = Padding.Empty;
            Controls.Add(b);
        }
        gear.Text = "\uE713";
        gear.AccessibleName = "Настройки Токенплана";
        gear.Cursor = Cursors.Hand;
        gear.Click += delegate { ShowMenu(); };
        label.MouseDown += delegate(object sender, MouseEventArgs e) {
            pressed = e.Button == MouseButtons.Left && state != null && state[2] != "-"
                ? new ClickIntent(state[0], state[2], owner, Bounds) : null;
        };
        label.MouseUp += delegate(object sender, MouseEventArgs e) {
            var intent = pressed;
            pressed = null;
            if (e.Button == MouseButtons.Left && label.ClientRectangle.Contains(e.Location)) Send(intent);
        };
        menu.ShowImageMargin = false;
        menu.ShowCheckMargin = false;
        menu.DropShadowEnabled = true;
        menu.Renderer = new MenuRenderer();
        tick.Interval = 80;
        tick.Tick += delegate { UpdatePlacement(); };
        tick.Start();
    }

    bool IsDesktop(IntPtr hwnd) {
        int pid;
        return hwnd != IntPtr.Zero && GetWindowThreadProcessId(hwnd, out pid) != 0
            && pid == desktop.Id && IsWindowVisible(hwnd) && !IsIconic(hwnd);
    }

    // Inspect only button style and bounds. Do not query names, prompts or chats.
    Rectangle Locate(IntPtr hwnd) {
        var root = AutomationElement.FromHandle(hwnd);
        var buttons = new List<Rectangle>();
        var candidates = new List<Rectangle>();
        { var request = new CacheRequest();
            request.Add(AutomationElement.BoundingRectangleProperty);
            request.Add(AutomationElement.ClassNameProperty);
            request.Add(AutomationElement.IsOffscreenProperty);
            request.AutomationElementMode = AutomationElementMode.None;
            using (request.Activate()) {
                var condition = new AndCondition(
                    new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Button),
                    new PropertyCondition(AutomationElement.ProcessIdProperty, desktop.Id));
                foreach (AutomationElement b in root.FindAll(TreeScope.Descendants, condition)) {
                    var r = b.Cached.BoundingRectangle;
                    if (b.Cached.IsOffscreen || r.IsEmpty || r.Height < 1 || r.Width < 1) continue;
                    var rect = new Rectangle((int)r.X, (int)r.Y, (int)r.Width, (int)r.Height);
                    var style = b.Cached.ClassName ?? "";
                    if (style.Contains("h-token-button-composer") && style.Contains("/composer-control:")
                        && style.Contains("min-w-0")) candidates.Add(rect);
                    buttons.Add(rect);
                }
            }
        }
        if (candidates.Count != 1) return Rectangle.Empty;
        var model = candidates[0];
        int left = int.MinValue;
        foreach (var r in buttons)
            if (r.Right <= model.Left && r.Top < model.Bottom && r.Bottom > model.Top)
                left = Math.Max(left, r.Right);
        return Gap(left, model);
    }

    internal static Rectangle Gap(int left, Rectangle model) {
        int h = model.Height;
        if (h < 16 || h > 180 || left == int.MinValue) return Rectangle.Empty;
        int right = model.Left - h / 3;
        int width = Math.Min(8*h, right - left - h/5);
        if (width < h) return Rectangle.Empty;
        return new Rectangle(right-width, model.Top, width, h);
    }

    void Observe() {
        while (!stopping) {
            var hwnd = GetForegroundWindow();
            Box frame;
            try {
                if (hwnd == panelHandle || hwnd == menuHandle) hwnd = owner;
                if (IsDesktop(hwnd) && GetWindowRect(hwnd, out frame)) {
                    var bounds = Locate(hwnd);
                    slot = bounds.IsEmpty ? null : new Slot {
                        Owner=hwnd, Frame=frame, Bounds=bounds, Updated=clock.ElapsedMilliseconds
                    };
                } else if (hwnd != panelHandle && hwnd != menuHandle) {
                    slot = null;
                }
            } catch (Exception) { slot = null; } // Window closed or UI Automation is not ready.
            Thread.Sleep(350);
        }
    }

    IntPtr panelHandle, menuHandle;
    void HidePanel() {
        pressed = null;
        if (menu.Visible) menu.Close();
        if (Visible) Hide();
    }

    internal static bool ShouldRestoreOrder(IntPtr host, IntPtr foreground, IntPtr atPanel, bool menuOpen) {
        return host != IntPtr.Zero && foreground == host && atPanel == host && !menuOpen;
    }

    void UpdatePlacement() {
        try {
            if (desktop.HasExited || stopping) { Application.ExitThread(); return; }
        } catch (InvalidOperationException) { Application.ExitThread(); return; }
          catch (Win32Exception) { Application.ExitThread(); return; }
        var s = slot;
        var fg = GetForegroundWindow();
        Box frame;
        if (s == null || state == null || !IsDesktop(s.Owner) ||
            (fg != s.Owner && fg != panelHandle && fg != menuHandle) ||
            !GetWindowRect(s.Owner, out frame) || !frame.Equals(s.Frame) ||
            clock.ElapsedMilliseconds - s.Updated > 1800) {
            HidePanel();
            return;
        }
        if (owner != s.Owner) { HidePanel(); owner = s.Owner; }
        var area = s.Bounds;
        int height = area.Height;
        // Match the composer's own surface, including an in-app theme override.
        Point sample = new Point(area.Right+2, area.Top+height/2);
        if (GetAncestor(WindowFromPoint(sample), 2) != owner) { HidePanel(); return; }
        var dc = GetDC(IntPtr.Zero);
        if (dc == IntPtr.Zero) { HidePanel(); return; }
        uint pixel;
        try { pixel = GetPixel(dc, sample.X, sample.Y); }
        finally { ReleaseDC(IntPtr.Zero, dc); }
        if (pixel == 0xffffffff) { HidePanel(); return; }
        Color bg = ColorTranslator.FromWin32((int)pixel);
        bool dark = bg.GetBrightness() < 0.5f;
        Color fgColor = dark ? Color.FromArgb(241,241,241) : Color.FromArgb(38,38,38);
        Color hot = dark ? Color.FromArgb(69,69,69) : Color.FromArgb(237,237,237);
        BackColor = bg;
        int fontSize = Math.Max(9, (int)Math.Round(height*0.44));
        SetFont(label, "Segoe UI", fontSize);
        SetFont(gear, "Segoe MDL2 Assets", (float)(height * 0.46));
        int size = height * 7 / 8;
        string text = state[1];
        int w = WidthOf(text);
        if (w + size > area.Width && state[2] != "-") {
            text = "Активировать"; w = WidthOf(text);
        }
        compact = w + size > area.Width;
        if (compact) w = 0;
        var bounds = new Rectangle(area.Right-size-w, area.Y+(height-size)/2, size+w, size);
        if (Bounds != bounds) {
            pressed = null;
            if (menu.Visible) menu.Close();
            Bounds = bounds;
        }
        label.Visible = !compact;
        label.Text = text;
        label.AccessibleName = state[1];
        label.TextAlign = ContentAlignment.MiddleCenter;
        label.Cursor = state[2] == "-" ? Cursors.Default : Cursors.Hand;
        gear.SetBounds(w, 0, size, size);
        label.SetBounds(0, 0, w, size);
        foreach (var b in new[] {label, gear}) {
            b.BackColor = bg; b.ForeColor = fgColor;
            b.FlatAppearance.MouseOverBackColor = b == gear || state[2] != "-" ? hot : bg;
            b.FlatAppearance.MouseDownBackColor = b.FlatAppearance.MouseOverBackColor;
        }
        menu.BackColor = dark ? Color.FromArgb(40,40,42) : Color.White;
        menu.ForeColor = fgColor;
        if (!Visible) Show(new OwnerHandle { Handle=owner });
        // A window restored from the tray can cover its own visible panel.
        // Repair that inversion only. Never activate the panel or make it topmost.
        var center = new Point(bounds.Left + bounds.Width/2, bounds.Top + bounds.Height/2);
        var atPanel = GetAncestor(WindowFromPoint(center), 2);
        if (ShouldRestoreOrder(owner, GetForegroundWindow(), atPanel, menu.Visible)) {
            const uint noSize = 1, noMove = 2, noActivate = 0x10, noOwnerZOrder = 0x200;
            SetWindowPos(Handle, IntPtr.Zero, 0, 0, 0, 0, noSize | noMove | noActivate | noOwnerZOrder);
        }
    }

    int WidthOf(string text) {
        return TextRenderer.MeasureText(text,label.Font,Size.Empty,TextFormatFlags.NoPadding).Width
            + (int)Math.Ceiling(label.Font.Size*1.25);
    }
    static void SetFont(Button b, string family, float size) {
        if (b.Font.Unit == GraphicsUnit.Pixel && Math.Abs(b.Font.Size-size)<0.01) return;
        var old = b.Font;
        b.Font = new Font(family, size, FontStyle.Regular, GraphicsUnit.Pixel);
        if (old.Unit == GraphicsUnit.Pixel) old.Dispose();
    }

    void Send(ClickIntent intent) {
        var s = slot;
        Box frame;
        if (intent == null || !Visible || !IsDesktop(owner) || state == null ||
            !intent.Matches(state[0],owner,Bounds) || s == null || s.Owner != owner ||
            !GetWindowRect(owner, out frame) || !s.Frame.Equals(frame)) return;
        Console.WriteLine(intent.Nonce + " " + intent.ActionName);
        Console.Out.Flush();
    }

    void ShowMenu() {
        if (state == null || !IsDesktop(owner)) return;
        while (menu.Items.Count != 0) {
            var item = menu.Items[0];
            menu.Items.RemoveAt(0);
            item.Dispose();
        }
        menu.Font = label.Font;
        menu.Items.Add(new ToolStripLabel("Токенплан"));
        if (compact || state[4] != "")
            menu.Items.Add(new ToolStripLabel(state[4] == "" ? state[1] : state[4]));
        if (state[2] == "billing" && compact) {
            var activate = new ClickIntent(state[0], "billing", owner, Bounds);
            menu.Items.Add("Активировать Токенплан", null, delegate { Send(activate); });
        }
        if (state[3] != "-") {
            var account = new ClickIntent(state[0], state[3], owner, Bounds);
            menu.Items.Add(state[3] == "logout" ? "Выйти из Токенплана" : "Войти в Токенплан",
                null, delegate { Send(account); });
        }
        foreach (ToolStripItem item in menu.Items) {
            item.Padding = new Padding(12, 6, 12, 6);
            item.TextAlign = ContentAlignment.MiddleLeft;
        }
        menu.Show(gear, new Point(gear.Width,-5), ToolStripDropDownDirection.AboveLeft);
    }

    sealed class MenuRenderer : ToolStripSystemRenderer {
        protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e) {
            var bar = e.ToolStrip;
            using (var pen = new Pen(Color.FromArgb(50,bar.ForeColor)))
                e.Graphics.DrawRectangle(pen, 0, 0, bar.Width-1, bar.Height-1);
        }
        protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e) {
            if (e.Item.Selected)
                using (var brush = new SolidBrush(Color.FromArgb(28,e.ToolStrip.ForeColor)))
                    e.Graphics.FillRectangle(brush, 4, 0, e.Item.Width-8, e.Item.Height);
        }
        protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e) {
            e.TextColor = e.ToolStrip.ForeColor;
            base.OnRenderItemText(e);
        }
    }

    void ReadStatus() {
        try {
            string line;
            while ((line=Console.ReadLine()) != null) {
                var fields = Encoding.UTF8.GetString(Convert.FromBase64String(line)).Split('\t');
                if (fields.Length != 5) break;
                BeginInvoke((Action)delegate {
                    if (state == null || state[0] != fields[0]) {
                        pressed = null;
                        menu.Close();
                    }
                    state = fields;
                    UpdatePlacement();
                    hint.SetToolTip(gear, fields[4] == "" ? fields[1] : fields[4]);
                    hint.SetToolTip(label, fields[4] == "" ? fields[1] : fields[4]);
                });
            }
        } catch (Exception) { }
        stopping=true;
    }

    [STAThread]
    static int Main(string[] args) {
        int pid;
        long stamp;
        if (args.Length != 2 || !int.TryParse(args[0], out pid) || pid <= 0 ||
            !long.TryParse(args[1], out stamp) || stamp <= 0) return 2;
        SetProcessDpiAwarenessContext(new IntPtr(-4));
        Application.EnableVisualStyles();
        try {
            using (var process = Process.GetProcessById(pid)) {
                var family = new StringBuilder(256);
                uint size = (uint)family.Capacity;
                if (process.HasExited || process.StartTime.ToFileTimeUtc() != stamp ||
                    GetPackageFamilyName(process.Handle, ref size, family) != 0 ||
                    family.ToString() != "OpenAI.Codex_2p2nqsd0c76g0") return 0;
                Run(process);
            }
        } catch (ArgumentException) { return 0; }
          catch (InvalidOperationException) { return 0; }
          catch (Win32Exception) { return 0; }
        return 0;
    }

    static void Run(Process process) {
        using (var panel = new ComposerPanel(process)) {
            panel.panelHandle = panel.Handle;
            panel.menuHandle = panel.menu.Handle;
            new Thread(panel.Observe) { IsBackground = true }.Start();
            new Thread(panel.ReadStatus) { IsBackground = true }.Start();
            Application.Run();
            panel.stopping = true;
        }
    }
}
