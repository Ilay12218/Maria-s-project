import socket
import os
import random
from PIL import Image
from constants import IP, PORT
from encrypt import Encryption

class Client:
    def __init__(self):
        self.client_socket = None
        self.encryptor = Encryption()

    def connect_to_server(self):
        try:
            self.client_socket = socket.socket()
            self.client_socket.connect((IP, PORT))
            print("Connected to server")
        except Exception as e:
            print(f"Error connecting to server: {e}")
            self.client_socket = None

    def login(self):
        username = input("Enter username: ")
        password = input("Enter password: ")
        self.encryptor.send_encrypted_message(self.client_socket, username)
        self.encryptor.send_encrypted_message(self.client_socket, password)
        resp = self.encryptor.receive_encrypted_message(self.client_socket)
        print(resp)
        if resp == "WRONG_PASSWORD":
            return False
        return True

    def run(self):
        self.connect_to_server()
        if not self.client_socket:
            return
        if not self.login():
            print("Login failed. Closing.")
            return

        client_id = str(random.randint(1, 6))
        self.encryptor.send_encrypted_message(self.client_socket, client_id)

        while True:
            menu = self.encryptor.receive_encrypted_message(self.client_socket)
            print(menu)
            option = input("Choose option: ")
            self.encryptor.send_encrypted_message(self.client_socket, option)

            if option == "1":
                print("Hide data flow… (implemented on server)")
            elif option == "2":
                print("Decode data flow… (implemented on server)")
            elif option == "3":
                print("Logging out…")
                break
            elif option == "4":
                msg = input("Enter broadcast message: ")
                self.encryptor.send_encrypted_message(self.client_socket, msg)
            else:
                print("Invalid option")

        self.client_socket.close()

if __name__ == "__main__":
    client = Client()
    client.run()
