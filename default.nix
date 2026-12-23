{ pkgs ? import <nixpkgs> { }
, lib ? pkgs.lib
, python3Packages ? pkgs.python3Packages
, cuda ? false  # Whisper on an NVIDIA graphics card: CTranslate2 built with CUDA, which is unfree
}:

let
  pypkgs = if !cuda then python3Packages else python3Packages.overrideScope (final: prev: {
    ctranslate2 = prev.ctranslate2.override {
      ctranslate2-cpp = pkgs.ctranslate2.override { withCUDA = true; withCuDNN = true; };
    };
  });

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

  supertonic = pypkgs.buildPythonPackage rec {
    pname = "supertonic";
    version = "1.3.1";
    format = "wheel";
    src = pkgs.fetchurl {
      url = "https://files.pythonhosted.org/packages/8f/9f/d3c0367115b378d09a3866502609841c283fbd48c5b8f58902a03f81b752/supertonic-1.3.1-py3-none-any.whl";
      sha256 = "0079c9d4166008b8a6eeae95f20c092148786b7232192dd3dd9f358960c6c077";
    };
    propagatedBuildInputs = with pypkgs; [
      onnxruntime
      numpy
      soundfile
      huggingface-hub
    ];
    doCheck = false;
  };

  linnet-tts = pypkgs.buildPythonPackage rec {
    pname = "linnet-tts";
    version = "0.4.0";
    format = "wheel";
    src = pkgs.fetchurl {
      url = "https://files.pythonhosted.org/packages/7c/df/d2599e611f01248ade17e83c761db68517fe5f0d183529c37d61914396f8/linnet_tts-0.4.0-cp39-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl";
      sha256 = "d581abe109c8ecbe24d5aebb0640180a45dba67c73c1f4f54401563a4f0785cb";
    };
    nativeBuildInputs = [ pkgs.autoPatchelfHook ];
    buildInputs = [ pkgs.stdenv.cc.cc.lib ];
    propagatedBuildInputs = [ pypkgs.numpy ];
    doCheck = false;
  };

  voicesynth = pypkgs.buildPythonPackage rec {
    pname = "voicesynth";
    version = "0.8.0";
    format = "wheel";
    src = pkgs.fetchurl {
      url = "https://files.pythonhosted.org/packages/74/fb/f15633776a7b78a9b72ca9568a62c4e80bf5a57ee5c24d90a12792aaeac4/voicesynth-0.8.0-py3-none-any.whl";
      sha256 = "8b2b810edebeb91e1b30342661e5517b32915e816efeb610ce1a4c41107fffaa";
    };
    propagatedBuildInputs = with pypkgs; [
      numpy
      scipy
      onnxruntime
      num2words
    ];
    doCheck = false;
  };

  runtimeDeps = with pkgs; [
    (mpv.override { scripts = [ mpvScripts.mpris ]; }) # SoundCloud's player shows in the media controls
    yt-dlp # with which that mpv opens SoundCloud's tracks
    brightnessctl
    upower
    wireplumber
    pulseaudio
    espeak-ng
    playerctl
    qrencode # the phone app's pairing code, `stewart --phone pair`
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
        || path == toString ./desktop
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
    ruamel-yaml
    num2words
    snowballstemmer
    pymorphy3
    pymorphy3-dicts-ru
    yt-dlp
    numpy
    mpv
    requests
    lxml
    beautifulsoup4
    plyer
    ytmusicapi
    pyaudio
    soundfile
    linnet-tts
    supertonic
    voicesynth
    onnxruntime
    scipy
    vosk
    faster-whisper
    onnx-asr
    huggingface-hub
  ];

  # Which code it is, recorded with each request for the analysis of the sessions (utils/constants.py): the commit
  # and the start of the source's store hash, too short for Nix to keep the source as a dependency.
  build = "${if builtins.pathExists ./.git then lib.commitIdFromGitRepo ./.git else "unknown"} ${builtins.substring 11 12 (builtins.unsafeDiscardStringContext (toString src))}";

  makeWrapperArgs = [
    "--set" "STEWART_BUILD" build
    "--prefix" "PATH" ":" "${lib.makeBinPath runtimeDeps}"
    # The `stewart --<tool>` the agent runs is this build, not another one installed in the system.
    "--prefix" "PATH" ":" "${placeholder "out"}/bin"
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
