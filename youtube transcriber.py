import os
import re
import threading
import tkinter as tk
from tkinter import filedialog, messagebox


def extract_video_id(url: str) -> str | None:
    if not url:
        return None
    patterns = [
        r"(?:v=)([A-Za-z0-9_-]{11})",
        r"(?:youtu\.be/)([A-Za-z0-9_-]{11})",
        r"(?:youtube\.com/embed/)([A-Za-z0-9_-]{11})",
        r"(?:youtube\.com/shorts/)([A-Za-z0-9_-]{11})",
    ]
    for pat in patterns:
        match = re.search(pat, url)
        if match:
            return match.group(1)
    return None


def fetch_transcript(video_id: str) -> str:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except Exception as exc:
        raise RuntimeError(
            "Missing dependency: youtube-transcript-api. "
            "Install with: pip install youtube-transcript-api"
        ) from exc

    if hasattr(YouTubeTranscriptApi, "list_transcripts"):
        transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
        try:
            transcript = transcript_list.find_transcript(["en"])
        except Exception:
            transcript = transcript_list.find_generated_transcript(["en"])
        lines = transcript.fetch()
    else:
        # Older versions expose only get_transcript
        lines = YouTubeTranscriptApi.get_transcript(video_id, languages=["en"])

    return "\n".join(item["text"] for item in lines)


class TranscriberUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("YouTube Transcriber")
        self.geometry("760x520")
        self.minsize(680, 480)

        self.url_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Ready.")
        self.output_path_var = tk.StringVar(value=self._default_output_path())

        self._build_ui()

    def _default_output_path(self) -> str:
        return os.path.join(os.getcwd(), "transcript.txt")

    def _build_ui(self):
        root = tk.Frame(self, padx=16, pady=16)
        root.pack(fill="both", expand=True)

        title = tk.Label(root, text="YouTube Link", font=("Segoe UI", 12, "bold"))
        title.pack(anchor="w")

        url_row = tk.Frame(root)
        url_row.pack(fill="x", pady=(6, 12))

        url_entry = tk.Entry(url_row, textvariable=self.url_var)
        url_entry.pack(side="left", fill="x", expand=True)
        url_entry.focus()

        paste_btn = tk.Button(url_row, text="Paste", command=self._paste_clipboard)
        paste_btn.pack(side="left", padx=(8, 0))

        output_row = tk.Frame(root)
        output_row.pack(fill="x", pady=(0, 10))

        output_label = tk.Label(output_row, text="Save To", width=10, anchor="w")
        output_label.pack(side="left")

        output_entry = tk.Entry(output_row, textvariable=self.output_path_var)
        output_entry.pack(side="left", fill="x", expand=True)

        browse_btn = tk.Button(output_row, text="Browse", command=self._browse_output)
        browse_btn.pack(side="left", padx=(8, 0))

        action_row = tk.Frame(root)
        action_row.pack(fill="x", pady=(0, 10))

        self.transcribe_btn = tk.Button(action_row, text="Transcribe", command=self._start_transcription)
        self.transcribe_btn.pack(side="left")

        clear_btn = tk.Button(action_row, text="Clear", command=self._clear_output)
        clear_btn.pack(side="left", padx=(8, 0))

        status = tk.Label(root, textvariable=self.status_var, fg="#444")
        status.pack(anchor="w", pady=(0, 8))

        self.output_box = tk.Text(root, wrap="word")
        self.output_box.pack(fill="both", expand=True)

    def _paste_clipboard(self):
        try:
            text = self.clipboard_get()
        except tk.TclError:
            text = ""
        self.url_var.set(text)

    def _browse_output(self):
        path = filedialog.asksaveasfilename(
            title="Save transcript as",
            defaultextension=".txt",
            filetypes=[("Text Files", "*.txt")],
            initialfile=os.path.basename(self.output_path_var.get() or "transcript.txt"),
        )
        if path:
            self.output_path_var.set(path)

    def _clear_output(self):
        self.output_box.delete("1.0", tk.END)
        self.status_var.set("Cleared.")

    def _start_transcription(self):
        url = self.url_var.get().strip()
        video_id = extract_video_id(url)
        if not video_id:
            messagebox.showerror("Invalid Link", "Please enter a valid YouTube link.")
            return

        self.status_var.set("Transcribing... (this may take a few seconds)")
        self.transcribe_btn.config(state="disabled")

        threading.Thread(target=self._run_transcription, args=(video_id,), daemon=True).start()

    def _run_transcription(self, video_id: str):
        try:
            text = fetch_transcript(video_id)
            self._write_output(text)
        except Exception as exc:
            self._show_error(str(exc))
        finally:
            self._set_ready()

    def _write_output(self, text: str):
        path = self.output_path_var.get().strip() or self._default_output_path()
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
        except Exception as exc:
            self._show_error(f"Failed to save file: {exc}")
            return

        self.output_box.delete("1.0", tk.END)
        self.output_box.insert(tk.END, text)
        self.status_var.set(f"Done. Saved to {path}")

    def _show_error(self, message: str):
        self.status_var.set("Error.")
        messagebox.showerror("Transcription Error", message)

    def _set_ready(self):
        self.transcribe_btn.config(state="normal")


if __name__ == "__main__":
    app = TranscriberUI()
    app.mainloop()
