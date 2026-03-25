from __future__ import annotations

import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk


WINDOW_TITLE = "YouTube English Transcriber"
DEFAULT_FILE_NAME = "youtube_transcript_en.txt"
URL_PATTERNS = [
    r"(?:v=)([A-Za-z0-9_-]{11})",
    r"(?:youtu\.be/)([A-Za-z0-9_-]{11})",
    r"(?:youtube\.com/embed/)([A-Za-z0-9_-]{11})",
    r"(?:youtube\.com/shorts/)([A-Za-z0-9_-]{11})",
    r"(?:youtube\.com/live/)([A-Za-z0-9_-]{11})",
]


def extract_video_id(url: str) -> str | None:
    if not url:
        return None

    cleaned_url = url.strip()
    for pattern in URL_PATTERNS:
        match = re.search(pattern, cleaned_url)
        if match:
            return match.group(1)
    return None


def default_output_path() -> str:
    return str(Path.cwd() / DEFAULT_FILE_NAME)


def get_transcript_text(video_id: str) -> tuple[str, str]:
    try:
        from youtube_transcript_api import (
            NoTranscriptFound,
            TranscriptsDisabled,
            VideoUnavailable,
            YouTubeTranscriptApi,
        )
    except Exception as exc:
        raise RuntimeError(
            "Missing dependency: youtube-transcript-api.\n"
            "Install it with:\n"
            "  ytt.venv\\Scripts\\python.exe -m pip install youtube-transcript-api"
        ) from exc

    try:
        transcript_list = YouTubeTranscriptApi().list(video_id)
    except TypeError:
        transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
    except VideoUnavailable as exc:
        raise RuntimeError("The YouTube video is unavailable.") from exc
    except TranscriptsDisabled as exc:
        raise RuntimeError("Transcripts are disabled for this video.") from exc
    except Exception as exc:
        raise RuntimeError(f"Failed to load transcript list: {exc}") from exc

    transcript_source = None
    description = ""

    try:
        transcript_source = transcript_list.find_transcript(["en", "en-US", "en-GB"])
        description = "English transcript found."
    except NoTranscriptFound:
        try:
            transcript_source = transcript_list.find_generated_transcript(["en", "en-US", "en-GB"])
            description = "Auto-generated English transcript found."
        except NoTranscriptFound:
            transcript_source = None

    if transcript_source is None:
        try:
            available = next(iter(transcript_list))
        except StopIteration as exc:
            raise RuntimeError("No transcripts are available for this video.") from exc

        if getattr(available, "is_translatable", False):
            transcript_source = available.translate("en")
            description = "Translated transcript created in English."
        else:
            raise RuntimeError(
                "No English transcript is available, and the available transcript cannot be translated to English."
            )

    try:
        items = transcript_source.fetch()
    except Exception as exc:
        raise RuntimeError(f"Failed to fetch transcript lines: {exc}") from exc

    text_parts: list[str] = []
    for item in items:
        if isinstance(item, dict):
            chunk = item.get("text", "")
        else:
            chunk = getattr(item, "text", "")
        chunk = chunk.replace("\n", " ").strip()
        if chunk:
            text_parts.append(chunk)

    text = "\n".join(text_parts).strip()
    if not text:
        raise RuntimeError("The transcript was fetched, but it contained no text.")

    return text, description


def save_text_file(path: str, content: str) -> None:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


class TranscriberApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(WINDOW_TITLE)
        self.geometry("860x620")
        self.minsize(760, 520)
        self.configure(bg="#f4efe7")

        self.url_var = tk.StringVar()
        self.output_var = tk.StringVar(value=default_output_path())
        self.status_var = tk.StringVar(value="Paste a YouTube link to begin.")

        self._build_style()
        self._build_ui()

    def _build_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("Card.TFrame", background="#fffaf3")
        style.configure("App.TFrame", background="#f4efe7")
        style.configure("Title.TLabel", background="#fffaf3", foreground="#1d3557", font=("Segoe UI", 18, "bold"))
        style.configure("Body.TLabel", background="#fffaf3", foreground="#4a5568", font=("Segoe UI", 10))
        style.configure("Status.TLabel", background="#fffaf3", foreground="#8a5a00", font=("Segoe UI", 10, "italic"))
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))

    def _build_ui(self) -> None:
        outer = ttk.Frame(self, style="App.TFrame", padding=18)
        outer.pack(fill="both", expand=True)

        card = ttk.Frame(outer, style="Card.TFrame", padding=20)
        card.pack(fill="both", expand=True)

        ttk.Label(card, text="YouTube to English TXT", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            card,
            text="Fetch an English transcript from a YouTube video and save it as a .txt file.",
            style="Body.TLabel",
        ).pack(anchor="w", pady=(6, 18))

        ttk.Label(card, text="YouTube Link", style="Body.TLabel").pack(anchor="w")
        url_row = ttk.Frame(card, style="Card.TFrame")
        url_row.pack(fill="x", pady=(6, 14))

        self.url_entry = ttk.Entry(url_row, textvariable=self.url_var)
        self.url_entry.pack(side="left", fill="x", expand=True)
        self.url_entry.focus()

        ttk.Button(url_row, text="Paste", command=self._paste_from_clipboard).pack(side="left", padx=(8, 0))

        ttk.Label(card, text="Output File", style="Body.TLabel").pack(anchor="w")
        output_row = ttk.Frame(card, style="Card.TFrame")
        output_row.pack(fill="x", pady=(6, 14))

        ttk.Entry(output_row, textvariable=self.output_var).pack(side="left", fill="x", expand=True)
        ttk.Button(output_row, text="Browse", command=self._browse_output).pack(side="left", padx=(8, 0))

        action_row = ttk.Frame(card, style="Card.TFrame")
        action_row.pack(fill="x", pady=(0, 12))

        self.transcribe_button = ttk.Button(
            action_row,
            text="Transcribe",
            style="Accent.TButton",
            command=self._start_transcription,
        )
        self.transcribe_button.pack(side="left")

        ttk.Button(action_row, text="Clear", command=self._clear_output).pack(side="left", padx=(8, 0))

        ttk.Label(card, textvariable=self.status_var, style="Status.TLabel").pack(anchor="w", pady=(0, 10))

        self.output_box = scrolledtext.ScrolledText(
            card,
            wrap="word",
            font=("Consolas", 10),
            bg="#fffdf8",
            fg="#1f2933",
            insertbackground="#1f2933",
            relief="flat",
            padx=10,
            pady=10,
        )
        self.output_box.pack(fill="both", expand=True)

    def _paste_from_clipboard(self) -> None:
        try:
            clipboard_text = self.clipboard_get()
        except tk.TclError:
            clipboard_text = ""
        self.url_var.set(clipboard_text)

    def _browse_output(self) -> None:
        initial_path = Path(self.output_var.get() or default_output_path())
        selected = filedialog.asksaveasfilename(
            title="Save transcript as",
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt")],
            initialdir=str(initial_path.parent),
            initialfile=initial_path.name,
        )
        if selected:
            self.output_var.set(selected)

    def _clear_output(self) -> None:
        self.output_box.delete("1.0", tk.END)
        self.status_var.set("Output cleared.")

    def _start_transcription(self) -> None:
        url = self.url_var.get().strip()
        video_id = extract_video_id(url)
        if not video_id:
            messagebox.showerror("Invalid Link", "Please enter a valid YouTube video link.")
            return

        output_path = self.output_var.get().strip()
        if not output_path:
            self.output_var.set(default_output_path())
            output_path = self.output_var.get()

        self.status_var.set("Fetching transcript in the background...")
        self.transcribe_button.config(state="disabled")
        self.output_box.delete("1.0", tk.END)

        worker = threading.Thread(target=self._transcribe_worker, args=(video_id, output_path), daemon=True)
        worker.start()

    def _transcribe_worker(self, video_id: str, output_path: str) -> None:
        try:
            text, description = get_transcript_text(video_id)
            save_text_file(output_path, text)
            self.after(0, self._on_success, text, output_path, description)
        except Exception as exc:
            self.after(0, self._on_error, str(exc))

    def _on_success(self, text: str, output_path: str, description: str) -> None:
        self.output_box.delete("1.0", tk.END)
        self.output_box.insert(tk.END, text)
        self.status_var.set(f"{description} Saved to: {output_path}")
        self.transcribe_button.config(state="normal")

    def _on_error(self, message: str) -> None:
        self.status_var.set("Transcription failed.")
        self.transcribe_button.config(state="normal")
        messagebox.showerror("Transcription Error", message)


if __name__ == "__main__":
    app = TranscriberApp()
    app.mainloop()
