"""QR codes (SVG, sans dépendance d'image) pointant vers la fiche d'un équipement."""
import qrcode
import qrcode.image.svg


def qr_svg(url, boite=8):
    img = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=boite, border=2)
    return img.to_string()
