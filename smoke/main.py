from kivy.app import App
from kivy.uix.label import Label

class SmokeApp(App):
    def build(self):
        return Label(text="ARM64 / Android 16 — toolchain smoke test")

if __name__ == "__main__":
    SmokeApp().run()
