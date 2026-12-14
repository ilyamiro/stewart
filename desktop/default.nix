# The desktop app. `nix-build desktop` builds it; `nix-shell desktop` is its development shell.
{ pkgs ? import <nixpkgs> { }
, lib ? pkgs.lib
}:

pkgs.stdenv.mkDerivation {
  pname = "stewart-desktop";
  version = (builtins.fromTOML (builtins.readFile ../pyproject.toml)).project.version;

  src = lib.cleanSourceWith {
    src = ./.;
    filter = path: type: !(lib.hasPrefix "build" (baseNameOf path) || baseNameOf path == "result");
  };

  nativeBuildInputs = with pkgs; [
    cmake
    ninja
    qt6.wrapQtAppsHook
  ];

  buildInputs = with pkgs; [
    qt6.qtbase
    qt6.qtdeclarative
    qt6.qtshadertools
    qt6.qtsvg
    qt6.qtwayland
    kdePackages.syntax-highlighting
  ];

  cmakeFlags = [
    "-DFONT_FILES=${pkgs.inter}/share/fonts/truetype/Inter.ttc;${pkgs.jetbrains-mono}/share/fonts/truetype/JetBrainsMono-Regular.ttf;${pkgs.nerd-fonts.symbols-only}/share/fonts/truetype/NerdFonts/Symbols/SymbolsNerdFont-Regular.ttf"
  ];

  doCheck = true;

  meta = with lib; {
    description = "Desktop app of the Stewart assistant";
    homepage = "https://github.com/ilyamiro/stewart";
    license = licenses.agpl3Plus;
    platforms = platforms.linux;
    mainProgram = "stewart-desktop";
  };
}
