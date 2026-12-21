"""
camera.py — Jupyter'de donmayan, güvenli kamera oturumu.

Jupyter'de cv2.imshow kullanırken en sık görülen sorun: pencere X ile
kapatılınca ya da hücre hata verince kamera serbest bırakılmaz, pencere
"yanıt vermiyor" olur ve çekirdeği (kernel) yeniden başlatmak gerekir.

Çözüm: kamera bir context manager (with bloğu) içinde açılır. Döngü
NASIL biterse bitsin (q tuşu, X butonu, hata, Kernel > Interrupt),
__exit__ çalışır ve cap.release() + cv2.destroyAllWindows() garanti edilir.
"""
import platform

import cv2

from . import config


class CameraError(RuntimeError):
    """Kamera açılamadı / bağlantı koptu. Mesaj kullanıcıya doğrudan gösterilir."""


CAMERA_HELP = (
    "Kamera açılamadı (index={index}).\n"
    "  • Başka bir uygulama (Zoom, Teams, tarayıcı) kamerayı kullanıyor olabilir: kapatıp tekrar deneyin.\n"
    "  • Windows Ayarlar > Gizlilik > Kamera bölümünde masaüstü uygulamalarına izin verin.\n"
    "  • Harici kamera kullanıyorsanız src/config.py içinde CAMERA_INDEX = 1 yapmayı deneyin.\n"
    "  • Dizüstü bilgisayarda kamera kapağı / Fn kamera tuşu kapalı olabilir.")


class CameraSession:
    def __init__(self, index: int = config.CAMERA_INDEX,
                 width: int = config.FRAME_WIDTH, height: int = config.FRAME_HEIGHT,
                 window_name: str = config.WINDOW_NAME):
        self.index = index
        self.width = width
        self.height = height
        self.window_name = window_name
        self.cap = None
        self._shown_once = False

    # ---------------- context manager ----------------
    def __enter__(self):
        # Windows'ta DirectShow arka ucu kamerayı çok daha hızlı açar
        if not self._open():
            self.cap = None
            raise CameraError(CAMERA_HELP.format(index=self.index))
        cv2.namedWindow(self.window_name, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(self.window_name, self.width, self.height)
        return self

    def _open(self) -> bool:
        backend = cv2.CAP_DSHOW if platform.system() == "Windows" else cv2.CAP_ANY
        self.cap = cv2.VideoCapture(self.index, backend)
        if not self.cap.isOpened():
            self.cap = cv2.VideoCapture(self.index)  # Varsayılan arka uçla tekrar dene
        if not self.cap.isOpened():
            return False
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        return True

    def reopen(self) -> bool:
        """Bağlantı koptuğunda (USB çıkarıldı, sürücü takıldı) kamerayı yeniden açmayı dener."""
        if self.cap is not None:
            self.cap.release()
        ok = self._open()
        if ok:
            for _ in range(5):          # ilk birkaç kare çoğu kamerada boş gelir
                if self.cap.read()[0]:
                    return True
        return False

    def __exit__(self, exc_type, exc, tb):
        self.release()
        # KeyboardInterrupt (Kernel > Interrupt) hata olarak gösterilmesin
        return exc_type is KeyboardInterrupt

    def release(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        cv2.destroyAllWindows()
        # macOS/Windows'ta pencerenin gerçekten kapanması için olay döngüsünü birkaç kez işlet
        for _ in range(5):
            cv2.waitKey(1)
        print("Kamera ve pencereler güvenli şekilde kapatıldı.")

    # ---------------- kare okuma / gösterme ----------------
    def read(self):
        """(başarılı_mı, kare) döndürür."""
        if self.cap is None:
            return False, None
        return self.cap.read()

    def show(self, frame) -> int:
        """Kareyi gösterir, basılan tuşun kodunu döndürür (yoksa -1)."""
        cv2.imshow(self.window_name, frame)
        self._shown_once = True
        return cv2.waitKey(1) & 0xFF

    def window_closed(self) -> bool:
        """Kullanıcı pencereyi X butonuyla kapattı mı?"""
        if not self._shown_once:
            return False
        try:
            return cv2.getWindowProperty(self.window_name, cv2.WND_PROP_VISIBLE) < 1
        except cv2.error:
            return True
