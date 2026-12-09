{ pkgs ? import <nixpkgs> { }
, lib ? pkgs.lib
, python3Packages ? pkgs.python3Packages
}:

let
  pypkgs = python3Packages;

  vosk = pypkgs.buildPythonPackage rec {
    pname = "vosk";
    version = "0.3.45";
    format = "wheel";
    src = pkgs.fetchurl {
      url = "https://files.pythonhosted.org/packages/fc/ca/83398cfcd557360a3d7b2d732aee1c5f6999f68618d1645f38d53e14c9ff/vosk-0.3.45-py3-none-manylinux_2_12_x86_64.manylinux2010_x86_64.whl";
      sha256 = "25e025093c4399d7278f543568ed8cc5460ac3a4bf48c23673ace1e25d26619f";
    };
    nativeBuildInputs = [ pkgs.autoPatchelfHook ];
    buildInputs = [ pkgs.stdenv.cc.cc.lib ];
    propagatedBuildInputs = with pypkgs; [
      cffi
      requests
      srt
      tqdm
      websockets
    ];
    doCheck = false;
  };

  runtimeDeps = with pkgs; [
    mpv
    brightnessctl
    upower
    wireplumber
    pulseaudio
    espeak-ng
    whisper-cpp
    playerctl
  ];

in
pypkgs.buildPythonApplication rec {
  pname = "stewart";
  version = (builtins.fromTOML (builtins.readFile ./pyproject.toml)).project.version;
  pyproject = true;

  src = lib.cleanSourceWith {
    src = ./.;
    filter = path: type:
      let base = baseNameOf path; in
      !(base == ".git"
        || base == ".venv"
        || base == "__pycache__"
        || base == "docs"
        || base == "models"
        || base == "result");
  };

  nativeBuildInputs = [
    pypkgs.setuptools
    pypkgs.wheel
    pypkgs.pythonRelaxDepsHook
    pkgs.makeWrapper
  ];

  pythonRemoveDeps = [
    "python-mpv"
  ];

  propagatedBuildInputs = with pypkgs; [
    pyyaml
    num2words
    yt-dlp
    python-dotenv
    numpy
    mpv
    requests
    lxml
    beautifulsoup4
    plyer
    ytmusicapi
    pyaudio
    soundfile
    kokoro
    spacy-models.en_core_web_sm  # misaki's English G2P loads it; without it, it tries to pip-download at runtime
    torch
    scipy
    vosk
    faster-whisper
  ];

  makeWrapperArgs = [
    "--prefix" "PATH" ":" "${lib.makeBinPath runtimeDeps}"
    "--prefix" "LD_LIBRARY_PATH" ":" "${lib.makeLibraryPath [ pkgs.mpv pkgs.portaudio pkgs.stdenv.cc.cc.lib ]}"
  ];

  doCheck = false;

  passthru = { inherit runtimeDeps; };

  meta = with lib; {
    description = "Voice assistant for Linux";
    homepage = "https://github.com/ilyamiro/stewart";
    license = licenses.agpl3Plus;
    platforms = platforms.linux;
    mainProgram = "stewart";
  };
}
