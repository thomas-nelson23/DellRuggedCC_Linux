# Build and install on Arch / CachyOS from a checkout:  makepkg -si
pkgname=dellruggedcc-git
pkgver=0.1.0
pkgrel=1
pkgdesc="Linux control center for Dell Rugged devices (charging, stealth mode, thermal, radios, BIOS)"
arch=(any)
url="https://github.com/thomas-nelson23/dellruggedcc_linux"
license=(MIT)
depends=(python pyside6 qt6-svg polkit systemd)
optdepends=('wireplumber: mute sound in stealth mode')
makedepends=(git)
provides=(dellruggedcc)
conflicts=(dellruggedcc)
source=("$pkgname::git+file://$startdir")
sha256sums=(SKIP)

pkgver() {
  cd "$pkgname"
  printf '0.1.0.r%s.%s' "$(git rev-list --count HEAD)" "$(git rev-parse --short HEAD)"
}

package() {
  cd "$pkgname"
  make DESTDIR="$pkgdir" PREFIX=/usr install
  install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}
