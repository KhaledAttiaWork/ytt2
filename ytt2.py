from __future__ import annotations

import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk


WINDOW_TITLE = "YouTube English Transcriber"
DEFAULT_FILE_NAME = "youtube_transcript_en.txt"
DEFAULT_COMBINED_PLAYLIST_FILE_NAME = "playlist_transcripts_combined.txt"
URL_PATTERNS = [
    r"(?:v=)([A-Za-z0-9_-]{11})",
    r"(?:youtu\.be/)([A-Za-z0-9_-]{11})",
    r"(?:youtube\.com/embed/)([A-Za-z0-9_-]{11})",
    r"(?:youtube\.com/shorts/)([A-Za-z0-9_-]{11})",
    r"(?:youtube\.com/live/)([A-Za-z0-9_-]{11})",
]
PLAYLIST_PATTERNS = [
    r"(?:[?&]list=)([A-Za-z0-9_-]+)",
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


def extract_playlist_id(url: str) -> str | None:
    if not url:
        return None

    cleaned_url = url.strip()
    for pattern in PLAYLIST_PATTERNS:
        match = re.search(pattern, cleaned_url)
        if match:
            return match.group(1)
    return None


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned or "transcript"


def default_output_path() -> str:
    return str(Path.cwd() / DEFAULT_FILE_NAME)


def default_playlist_output_dir() -> str:
    return str(Path.cwd() / "playlist_transcripts")


def default_combined_playlist_output_path() -> str:
    return str(Path.cwd() / DEFAULT_COMBINED_PLAYLIST_FILE_NAME)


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


def get_playlist_entries(playlist_url: str) -> list[dict[str, str]]:
    try:
        from yt_dlp import YoutubeDL
    except Exception as exc:
        raise RuntimeError(
            "Missing dependency: yt-dlp.\n"
            "Install it with:\n"
            "  ytt.venv\\Scripts\\python.exe -m pip install yt-dlp"
        ) from exc

    options = {
        "quiet": True,
        "skip_download": True,
        "extract_flat": True,
    }

    try:
        with YoutubeDL(options) as ydl:
            info = ydl.extract_info(playlist_url, download=False)
    except Exception as exc:
        raise RuntimeError(f"Failed to load playlist: {exc}") from exc

    entries = info.get("entries") if isinstance(info, dict) else None
    if not entries:
        raise RuntimeError("No videos were found in the playlist.")

    playlist_entries: list[dict[str, str]] = []
    for index, entry in enumerate(entries, start=1):
        if not entry:
            continue
        video_id = entry.get("id")
        if not video_id:
            continue
        title = entry.get("title") or f"video_{index}"
        playlist_entries.append(
            {
                "index": str(index),
                "video_id": video_id,
                "title": title,
            }
        )

    if not playlist_entries:
        raise RuntimeError("The playlist loaded, but no usable video entries were found.")

    return playlist_entries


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
        self.mode_var = tk.StringVar(value="video")
        self.playlist_export_var = tk.StringVar(value="separated")
        self.output_var = tk.StringVar(value=default_output_path())
        self.status_var = tk.StringVar(value="Choose video or playlist mode, then paste a YouTube link.")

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
            text="Fetch English transcripts from a YouTube video or an entire playlist.",
            style="Body.TLabel",
        ).pack(anchor="w", pady=(6, 18))

        mode_row = ttk.Frame(card, style="Card.TFrame")
        mode_row.pack(fill="x", pady=(0, 12))

        ttk.Label(mode_row, text="Mode", style="Body.TLabel").pack(side="left")
        ttk.Radiobutton(mode_row, text="Video", value="video", variable=self.mode_var, command=self._update_mode_ui).pack(
            side="left", padx=(12, 6)
        )
        ttk.Radiobutton(
            mode_row,
            text="Playlist",
            value="playlist",
            variable=self.mode_var,
            command=self._update_mode_ui,
        ).pack(side="left")

        self.playlist_export_row = ttk.Frame(card, style="Card.TFrame")
        ttk.Label(self.playlist_export_row, text="Playlist Export", style="Body.TLabel").pack(side="left")
        ttk.Radiobutton(
            self.playlist_export_row,
            text="Separated",
            value="separated",
            variable=self.playlist_export_var,
            command=self._update_mode_ui,
        ).pack(side="left", padx=(12, 6))
        ttk.Radiobutton(
            self.playlist_export_row,
            text="Combined",
            value="combined",
            variable=self.playlist_export_var,
            command=self._update_mode_ui,
        ).pack(side="left")

        ttk.Label(card, text="YouTube Link", style="Body.TLabel").pack(anchor="w")
        url_row = ttk.Frame(card, style="Card.TFrame")
        url_row.pack(fill="x", pady=(6, 14))

        self.url_entry = ttk.Entry(url_row, textvariable=self.url_var)
        self.url_entry.pack(side="left", fill="x", expand=True)
        self.url_entry.focus()

        ttk.Button(url_row, text="Paste", command=self._paste_from_clipboard).pack(side="left", padx=(8, 0))

        self.output_label = ttk.Label(card, text="Output File", style="Body.TLabel")
        self.output_label.pack(anchor="w")
        output_row = ttk.Frame(card, style="Card.TFrame")
        output_row.pack(fill="x", pady=(6, 14))

        ttk.Entry(output_row, textvariable=self.output_var).pack(side="left", fill="x", expand=True)
        self.browse_button = ttk.Button(output_row, text="Browse", command=self._browse_output)
        self.browse_button.pack(side="left", padx=(8, 0))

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

        self._update_mode_ui()

    def _paste_from_clipboard(self) -> None:
        try:
            clipboard_text = self.clipboard_get()
        except tk.TclError:
            clipboard_text = ""
        self.url_var.set(clipboard_text)

    def _update_mode_ui(self) -> None:
        if self.mode_var.get() == "playlist":
            self.playlist_export_row.pack(fill="x", pady=(0, 12), before=self.output_label)
            if self.playlist_export_var.get() == "combined":
                self.output_label.config(text="Output File")
                if not self.output_var.get().strip() or not self.output_var.get().strip().lower().endswith(".txt"):
                    self.output_var.set(default_combined_playlist_output_path())
            else:
                self.output_label.config(text="Output Folder")
                if self.output_var.get().strip().lower().endswith(".txt") or not self.output_var.get().strip():
                    self.output_var.set(default_playlist_output_dir())
        else:
            self.playlist_export_row.pack_forget()
            self.output_label.config(text="Output File")
            if not self.output_var.get().strip() or not self.output_var.get().strip().lower().endswith(".txt"):
                self.output_var.set(default_output_path())

    def _browse_output(self) -> None:
        current_value = self.output_var.get().strip()

        if self.mode_var.get() == "playlist":
            if self.playlist_export_var.get() == "combined":
                initial_path = Path(current_value or default_combined_playlist_output_path())
                selected = filedialog.asksaveasfilename(
                    title="Save combined playlist transcript as",
                    defaultextension=".txt",
                    filetypes=[("Text files", "*.txt")],
                    initialdir=str(initial_path.parent),
                    initialfile=initial_path.name,
                )
            else:
                initial_dir = Path(current_value or default_playlist_output_dir())
                selected = filedialog.askdirectory(
                    title="Choose folder for playlist transcripts",
                    initialdir=str(initial_dir),
                )
        else:
            initial_path = Path(current_value or default_output_path())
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
        mode = self.mode_var.get()
        output_path = self.output_var.get().strip()

        if mode == "playlist":
            playlist_id = extract_playlist_id(url)
            if not playlist_id:
                messagebox.showerror("Invalid Link", "Please enter a valid YouTube playlist link.")
                return
            if not output_path:
                if self.playlist_export_var.get() == "combined":
                    self.output_var.set(default_combined_playlist_output_path())
                else:
                    self.output_var.set(default_playlist_output_dir())
                output_path = self.output_var.get()
            worker_args = (url, output_path, self.playlist_export_var.get())
            worker_target = self._playlist_worker
            self.status_var.set("Loading playlist and fetching transcripts...")
        else:
            video_id = extract_video_id(url)
            if not video_id:
                messagebox.showerror("Invalid Link", "Please enter a valid YouTube video link.")
                return
            if not output_path:
                self.output_var.set(default_output_path())
                output_path = self.output_var.get()
            worker_args = (video_id, output_path)
            worker_target = self._transcribe_worker
            self.status_var.set("Fetching transcript in the background...")

        self.transcribe_button.config(state="disabled")
        self.output_box.delete("1.0", tk.END)
        worker = threading.Thread(target=worker_target, args=worker_args, daemon=True)
        worker.start()

    def _transcribe_worker(self, video_id: str, output_path: str) -> None:
        try:
            text, description = get_transcript_text(video_id)
            save_text_file(output_path, text)
            self.after(0, self._on_success, text, output_path, description)
        except Exception as exc:
            self.after(0, self._on_error, str(exc))

    def _playlist_worker(self, playlist_url: str, output_path: str, export_mode: str) -> None:
        try:
            entries = get_playlist_entries(playlist_url)
            summary_lines: list[str] = []
            success_count = 0
            combined_parts: list[str] = []

            if export_mode == "combined":
                combined_target = Path(output_path).expanduser()
                combined_target.parent.mkdir(parents=True, exist_ok=True)
            else:
                target_dir = Path(output_path).expanduser()
                target_dir.mkdir(parents=True, exist_ok=True)

            for entry in entries:
                index = int(entry["index"])
                video_id = entry["video_id"]
                title = entry["title"]

                try:
                    transcript_text, description = get_transcript_text(video_id)
                    success_count += 1
                    if export_mode == "combined":
                        combined_parts.append(
                            "\n".join(
                                [
                                    f"Video {index:03d}: {title}",
                                    f"Video ID: {video_id}",
                                    f"Source: {description}",
                                    "",
                                    transcript_text,
                                ]
                            )
                        )
                        summary_lines.append(f"[OK] {index:03d} {title} -> added to combined export ({description})")
                    else:
                        file_name = f"{index:03d}_{sanitize_filename(title)}_{video_id}.txt"
                        file_path = target_dir / file_name
                        save_text_file(str(file_path), transcript_text)
                        summary_lines.append(f"[OK] {index:03d} {title} -> {file_name} ({description})")
                except Exception as exc:
                    summary_lines.append(f"[FAILED] {index:03d} {title} -> {exc}")

            if export_mode == "combined" and combined_parts:
                combined_text = ("\n\n" + ("=" * 72) + "\n\n").join(combined_parts)
                save_text_file(str(combined_target), combined_text)

            summary_text = "\n".join(summary_lines).strip()
            if not summary_text:
                raise RuntimeError("The playlist was loaded, but nothing was processed.")

            if export_mode == "combined":
                final_status = f"Playlist finished: {success_count}/{len(entries)} transcripts saved to {combined_target}"
            else:
                final_status = f"Playlist finished: {success_count}/{len(entries)} transcripts saved to {target_dir}"
            self.after(0, self._on_playlist_success, summary_text, final_status)
        except Exception as exc:
            self.after(0, self._on_error, str(exc))

    def _on_success(self, text: str, output_path: str, description: str) -> None:
        self.output_box.delete("1.0", tk.END)
        self.output_box.insert(tk.END, text)
        self.status_var.set(f"{description} Saved to: {output_path}")
        self.transcribe_button.config(state="normal")

    def _on_playlist_success(self, summary_text: str, status_text: str) -> None:
        self.output_box.delete("1.0", tk.END)
        self.output_box.insert(tk.END, summary_text)
        self.status_var.set(status_text)
        self.transcribe_button.config(state="normal")

    def _on_error(self, message: str) -> None:
        self.status_var.set("Transcription failed.")
        self.transcribe_button.config(state="normal")
        messagebox.showerror("Transcription Error", message)


if __name__ == "__main__":
    app = TranscriberApp()
    app.mainloop()
