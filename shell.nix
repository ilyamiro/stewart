# Development shell: the same Python dependencies and runtime tools as the package in default.nix.
{ pkgs ? import <nixpkgs> { }, cuda ? false }:  # cuda: see default.nix (NIXPKGS_ALLOW_UNFREE=1)

let
  stewart = import ./default.nix { inherit pkgs cuda; };
in
pkgs.mkShell {
  name = "stewart-shell";
  inputsFrom = [ stewart ];
  packages = stewart.passthru.runtimeDeps ++ (with pkgs; [
    ruff
    bubblewrap # these two for .agents/skills/stewart-analyze/scripts/sealed
    xdg-dbus-proxy
  ]);

  shellHook = ''
    export LD_LIBRARY_PATH="${pkgs.lib.makeLibraryPath [ pkgs.mpv pkgs.portaudio pkgs.stdenv.cc.cc.lib ]}:''${LD_LIBRARY_PATH:-}"
  '';
}
