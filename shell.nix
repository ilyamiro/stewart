# Development shell: the same Python dependencies and runtime tools as the package in default.nix.
{ pkgs ? import <nixpkgs> { } }:

let
  stewart = import ./default.nix { inherit pkgs; };
in
pkgs.mkShell {
  name = "stewart-shell";
  inputsFrom = [ stewart ];
  packages = stewart.passthru.runtimeDeps ++ [ pkgs.ruff ];

  shellHook = ''
    export LD_LIBRARY_PATH="${pkgs.lib.makeLibraryPath [ pkgs.mpv pkgs.portaudio pkgs.stdenv.cc.cc.lib ]}:''${LD_LIBRARY_PATH:-}"
  '';
}
