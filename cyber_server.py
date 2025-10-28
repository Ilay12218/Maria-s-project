import socket
import threading
import tkinter as tk
from tkinter import Label, scrolledtext, Toplevel, Listbox, Button
from datetime import datetime
from PIL import Image, ImageTk
import os
import time
import traceback

from constants import IP, PORT, DB_CONFIG
from db_manager import DatabaseManager
from create_tables import create_all_tables, populate_media_menu
from hide_png import DataHider
from decode_png import ImageExtractor
from encrypt import Encryption


# ----------------------------
# Safe paths + tolerant loaders
# ----------------------------
IMG_DIR = r"C:\Users\Ilay\Desktop\alin\images"
SND_DIR = r"C:\Users\Ilay\Desktop\alin\sounds"

SPLASH_PATH = os.path.join(IMG_DIR, "splash.png")
BG_PATH     = os.path.join(IMG_DIR, "background.png")
LOGO_PATH   = os.path.join(IMG_DIR, "logo.png")
INTRO_MP3   = os.path.join(SND_DIR, "intro.mp3")
THEME_MP3   = os.path.join(SND_DIR, "theme.mp3")


def safe_photo(path, size=None):
    """
    Load an image safely; if missing/broken, create a solid-color placeholder so GUI won't crash.
    """
    try:
        img = Image.open(path)
        if size:
            img = img.resize(size)
    except Exception as e:
        print(f"[WARN] Image load failed for {path}: {e}. Using placeholder.")
        from PIL import Image as PILImage
        img = PILImage.new("RGB", size or (400, 400), (25, 25, 25))
    return ImageTk.PhotoImage(img)


class Server:
    def __init__(self):
        # --- DB setup ---
        self.db_manager = DatabaseManager(**DB_CONFIG)

        # Ensure required tables + initial data
        try:
            create_all_tables(self.db_manager)
            populate_media_menu(self.db_manager)
        except Exception as e:
            print("[WARN] Table creation/populate failed:", e)

        # Encryption
        self.encryptor = Encryption()

        # GUI state
        self.root = tk.Tk()
        self.root.withdraw()  # start hidden while splash shows
        self.log_text = None
        self.client_listbox = None
        self.bg_image = None

        # Networking state
        self.connected_clients = []  # sockets for broadcast

    # ----------------------------
    # Audio (tolerant to failures)
    # ----------------------------
    def play_audio(self):
        try:
            import pygame
            pygame.mixer.init()
            if os.path.exists(INTRO_MP3):
                pygame.mixer.music.load(INTRO_MP3)
                pygame.mixer.music.play()
            else:
                print(f"[WARN] Missing {INTRO_MP3}, skipping intro.")
            if os.path.exists(THEME_MP3):
                pygame.mixer.music.queue(THEME_MP3)
            else:
                print(f"[WARN] Missing {THEME_MP3}, skipping theme.")
        except Exception as e:
            print(f"[WARN] Audio disabled: {e}")

    # ----------------------------
    # GUI helpers
    # ----------------------------
    def update_gui_log(self, message):
        if self.log_text:
            self.log_text.config(state=tk.NORMAL)
            self.log_text.insert(tk.END, message + "\n")
            self.log_text.config(state=tk.DISABLED)
            self.log_text.yview(tk.END)
        else:
            print(message)

    # ----------------------------
    # Login
    # ----------------------------
    def verify_user_fallback(self, username, password):
        """
        Used only if db_manager doesn't have verify_user().
        Creates users table (if needed) and checks/inserts hashed password.
        """
        import hashlib
        # Ensure users table exists
        try:
            self.db_manager.create_table(
                "users",
                "(username VARCHAR(255) PRIMARY KEY, password_hash VARCHAR(255))"
            )
        except Exception:
            pass

        # Check user
        try:
            cur = self.db_manager.conn.cursor()
            cur.execute("SELECT password_hash FROM users WHERE username = %s", (username,))
            row = cur.fetchone()
            hpw = hashlib.sha256(password.encode()).hexdigest()
            if not row:
                # create
                self.db_manager.insert_row(
                    "users",
                    "(username, password_hash)",
                    "(%s, %s)",
                    (username, hpw)
                )
                return True, "NEW_USER"
            else:
                if row[0] == hpw:
                    return True, "OK"
                else:
                    return False, "BAD_PASS"
        except Exception as e:
            return False, f"ERR:{e}"

    def handle_login(self, client_socket):
        username = self.encryptor.receive_encrypted_message(client_socket)
        password = self.encryptor.receive_encrypted_message(client_socket)

        ok, status = (False, "ERR")
        if hasattr(self.db_manager, "verify_user"):
            try:
                ok, status = self.db_manager.verify_user(username, password)
            except Exception as e:
                print("[WARN] db_manager.verify_user failed, using fallback:", e)
                ok, status = self.verify_user_fallback(username, password)
        else:
            ok, status = self.verify_user_fallback(username, password)

        if not ok and status == "BAD_PASS":
            self.encryptor.send_encrypted_message(client_socket, "WRONG_PASSWORD")
            client_socket.close()
            return False, None
        elif ok and status == "NEW_USER":
            self.encryptor.send_encrypted_message(client_socket, "NEW_USER_CREATED")
        elif ok:
            self.encryptor.send_encrypted_message(client_socket, "LOGIN_SUCCESS")
        else:
            self.encryptor.send_encrypted_message(client_socket, f"LOGIN_ERROR:{status}")
            client_socket.close()
            return False, None

        return True, username

    # ----------------------------
    # Client handling
    # ----------------------------
    def handle_client(self, client_socket):
        client_id = 'unknown'
        try:
            ok, username = self.handle_login(client_socket)
            if not ok:
                return
            self.connected_clients.append(client_socket)

            # Next message from client is their client_id
            client_id = self.encryptor.receive_encrypted_message(client_socket)
            client_ip, client_port = client_socket.getpeername()

            self.update_gui_log(f"Client {client_id} ({username}) connected from {client_ip}:{client_port}")

            while True:
                self.encryptor.send_encrypted_message(
                    client_socket,
                    "\n1: Hide Data\n2: Decode Data\n3: Logout\n4: Broadcast"
                )
                option = self.encryptor.receive_encrypted_message(client_socket)

                if option == "1":
                    hider = DataHider(client_socket, self.db_manager, client_id)
                    hider.run()
                elif option == "2":
                    extractor = ImageExtractor(client_socket, self.db_manager, client_id)
                    extractor.run()
                elif option == "3":
                    self.update_gui_log(f"Client {client_id} ({username}) disconnected.")
                    break
                elif option == "4":
                    msg = self.encryptor.receive_encrypted_message(client_socket)
                    for s in list(self.connected_clients):
                        if s is not client_socket:
                            try:
                                self.encryptor.send_encrypted_message(
                                    s, f"[Broadcast from {username}] {msg}"
                                )
                            except Exception:
                                try:
                                    s.close()
                                except Exception:
                                    pass
                                if s in self.connected_clients:
                                    self.connected_clients.remove(s)
                else:
                    self.encryptor.send_encrypted_message(client_socket, "Invalid option.")

        except Exception as e:
            self.update_gui_log(f"[ERR] handle_client ({client_id}) failed: {e}")
            traceback.print_exc()
        finally:
            if client_socket in self.connected_clients:
                self.connected_clients.remove(client_socket)
            try:
                client_socket.close()
            except Exception:
                pass

    # ----------------------------
    # Socket accept loop
    # ----------------------------
    def start_server(self):
        try:
            server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server_socket.bind((IP, PORT))
            server_socket.listen()
            self.update_gui_log(f"Server started on {IP}:{PORT} ...")
            while True:
                client_socket, addr = server_socket.accept()
                self.update_gui_log(f"New connection from {addr}")
                threading.Thread(
                    target=self.handle_client, args=(client_socket,), daemon=True
                ).start()
        except Exception as e:
            tb = traceback.format_exc()
            self.update_gui_log(f"[ERR] start_server crashed: {e}\n{tb}")

    # ----------------------------
    # GUI build
    # ----------------------------
    def create_gui(self):
        print("[INIT] create_gui() starting")
        try:
            self.play_audio()
        except Exception as e:
            print("[WARN] play_audio failed:", e)

        try:
            splash = Toplevel(self.root)
            splash.geometry("400x400")
            splash.overrideredirect(True)
            logo_photo = safe_photo(SPLASH_PATH, size=(400, 400))
            label = Label(splash, image=logo_photo)
            label.image = logo_photo
            label.pack()
            splash.update()
            time.sleep(2)
            splash.destroy()
        except Exception as e:
            print("[WARN] Splash failed:", e)

        try:
            self.root.destroy()
        except Exception:
            pass
        self.root = tk.Tk()
        self.root.title("Server GUI")
        self.root.geometry("600x520")

        try:
            self.bg_image = safe_photo(BG_PATH, size=(600, 520))
            bg_label = Label(self.root, image=self.bg_image)
            bg_label.place(relwidth=1, relheight=1)
        except Exception as e:
            print("[WARN] Background failed:", e)

        self.log_text = scrolledtext.ScrolledText(
            self.root, state=tk.DISABLED, wrap=tk.WORD, height=10, bg='black', fg='white'
        )
        self.log_text.pack(expand=True, fill='both', padx=10, pady=5)

        Label(self.root, text="MASKER Customers",
              font=("Arial", 14, "bold"), fg="white", bg="black").pack(pady=5)

        self.client_listbox = Listbox(self.root, bg='black', fg='white')
        self.client_listbox.pack(expand=True, fill='both', padx=10, pady=5)

        print("[INIT] launching server thread…")
        threading.Thread(target=self.start_server, daemon=True).start()

        print("[INIT] entering mainloop()")
        self.root.mainloop()


if __name__ == "__main__":
    server = Server()
    server.create_gui()
