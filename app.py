import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path
from queue import Empty, SimpleQueue
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from encoder import export, frame_period, image_frame


class GifMaker:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.paths: list[Path] = []
        self.preview: ImageTk.PhotoImage | None = None
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.updates: SimpleQueue[str] = SimpleQueue()
        self.job: Future[int] | None = None
        self.target: Path | None = None
        self.format = tk.StringVar(value="GIF")
        self.mode = tk.StringVar(value="Speed (images/sec)")
        self.timing = tk.StringVar(value="5")
        self.cap = tk.StringVar()
        self.status = tk.StringVar(value="Add JPEG, BMP, or PNG images to start.")
        self.controls: list[ttk.Widget] = []

        root.title("Local GIF Maker")
        root.minsize(720, 440)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        body = ttk.Frame(root, padding=16)
        body.grid(sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(2, weight=1)
        ttk.Label(body, text="Local GIF Maker", font=("Segoe UI", 18, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(body, text="Images play from top to bottom. Select a row to preview it.").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(4, 12)
        )

        listing = ttk.Frame(body)
        listing.grid(row=2, column=0, sticky="nsew")
        listing.columnconfigure(0, weight=1)
        listing.rowconfigure(0, weight=1)
        self.images = tk.Listbox(listing, exportselection=False, height=12)
        self.images.grid(row=0, column=0, sticky="nsew")
        self.images.bind("<<ListboxSelect>>", lambda _: self.show_preview())
        scrollbar = ttk.Scrollbar(listing, orient="vertical", command=self.images.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.images.configure(yscrollcommand=scrollbar.set)
        self.picture = ttk.Label(body, text="No image selected", anchor="center")
        self.picture.grid(row=2, column=1, padx=(16, 0), sticky="nsew")

        buttons = ttk.Frame(body)
        buttons.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 12))
        for label, command in (
            ("Add images...", self.add_images), ("Move up", lambda: self.move(-1)),
            ("Move down", lambda: self.move(1)), ("Remove", self.remove),
        ):
            button = ttk.Button(buttons, text=label, command=command)
            button.pack(side="left", padx=(0, 6))
            self.controls.append(button)

        options = ttk.Frame(body)
        options.grid(row=4, column=0, columnspan=2, sticky="ew")
        for column, (label, widget) in enumerate((
            ("Output", ttk.Combobox(
                options, textvariable=self.format, values=("GIF", "MP4"), width=8, state="readonly"
            )),
            ("Timing", ttk.Combobox(
                options, textvariable=self.mode, values=("Speed (images/sec)", "Total duration (sec)"),
                width=19, state="readonly",
            )),
            ("Value", ttk.Entry(options, textvariable=self.timing, width=9)),
            ("Max size (MB, optional)", ttk.Entry(options, textvariable=self.cap, width=12)),
        )):
            ttk.Label(options, text=label).grid(row=0, column=column, sticky="w")
            widget.grid(row=1, column=column, sticky="w", padx=(0, 12))
            self.controls.append(widget)
        button = ttk.Button(options, text="Export...", command=self.start_export)
        button.grid(row=1, column=4)
        self.controls.append(button)
        ttk.Label(body, textvariable=self.status, wraplength=670).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(12, 0)
        )

    def add_images(self) -> None:
        files = filedialog.askopenfilenames(
            parent=self.root, title="Add images",
            filetypes=(("JPEG, BMP, and PNG", "*.jpg *.jpeg *.bmp *.png"),),
        )
        if files:
            start = len(self.paths)
            self.paths.extend(Path(path) for path in sorted(files, key=lambda path: Path(path).name.casefold()))
            self.refresh(start)

    def refresh(self, selected: int) -> None:
        self.images.delete(0, tk.END)
        for index, path in enumerate(self.paths, 1):
            self.images.insert(tk.END, f"{index}. {path.name}")
        if self.paths:
            selected = min(selected, len(self.paths) - 1)
            self.images.selection_set(selected)
            self.images.see(selected)
        self.status.set(f"{len(self.paths)} image(s).")
        self.show_preview()

    def show_preview(self) -> None:
        selected = self.images.curselection()
        self.preview = None
        if selected:
            try:
                self.preview = ImageTk.PhotoImage(image_frame(self.paths[selected[0]], (256, 200)))
            except ValueError as error:
                self.picture.configure(image="", text="Preview unavailable")
                if self.job is None:
                    self.status.set(str(error))
                return
            self.picture.configure(image=self.preview, text="")
        else:
            self.picture.configure(image="", text="No image selected")

    def move(self, offset: int) -> None:
        selected = self.images.curselection()
        if selected:
            index = selected[0]
            new_index = index + offset
            if 0 <= new_index < len(self.paths):
                self.paths[index], self.paths[new_index] = self.paths[new_index], self.paths[index]
                self.refresh(new_index)

    def remove(self) -> None:
        selected = self.images.curselection()
        if selected:
            del self.paths[selected[0]]
            self.refresh(selected[0])

    def start_export(self) -> None:
        suffix = "." + self.format.get().lower()
        mode = "fps" if self.mode.get().startswith("Speed") else "duration"
        try:
            period = frame_period(self.timing.get(), mode, len(self.paths), suffix)
            cap = None
            if self.cap.get().strip():
                try:
                    cap = int(Fraction(self.cap.get().strip()) * 1_000_000)
                except (ValueError, ZeroDivisionError) as error:
                    raise ValueError("Enter a positive number for max size (MB).") from error
                if cap < 1:
                    raise ValueError("Enter a max size of at least 0.000001 MB (1 byte).")
        except ValueError as error:
            messagebox.showerror("Check export settings", str(error), parent=self.root)
            return
        name = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=suffix, filetypes=((self.format.get(), f"*{suffix}"),)
        )
        if not name:
            return
        target = Path(name)
        if target.suffix.lower() != suffix:
            messagebox.showerror("Check output name", f"Use the {suffix} extension.", parent=self.root)
            return
        self.target = target
        self.status.set("Preparing export...")
        for widget in self.controls:
            widget.state(["disabled"])
        self.job = self.worker.submit(export, tuple(self.paths), target, period, cap, self.updates.put)
        self.root.after(100, self.check_export)

    def check_export(self) -> None:
        job, target = self.job, self.target
        if job is None or target is None:
            return
        done = job.done()
        try:
            while True:
                self.status.set(self.updates.get_nowait())
        except Empty:
            pass
        if not done:
            self.root.after(100, self.check_export)
            return
        self.job = None
        for widget in self.controls:
            widget.state(["!disabled"])
        try:
            size = job.result()
        except (OSError, ValueError, RuntimeError) as error:
            self.status.set("Export failed. No output was replaced.")
            messagebox.showerror("Export failed", str(error), parent=self.root)
        else:
            self.status.set(f"Saved {target.name} ({size:,} bytes).")

    def close(self) -> None:
        if self.job is not None:
            messagebox.showinfo("Export in progress", "Wait for the export to finish.", parent=self.root)
            return
        self.worker.shutdown()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    GifMaker(root)
    root.mainloop()
