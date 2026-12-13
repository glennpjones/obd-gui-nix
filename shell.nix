{ pkgs ? import <nixpkgs> { } }:

let
  py = pkgs.python3;

  # python-OBD isn't in nixpkgs, so build it from PyPI
  obd = py.pkgs.buildPythonPackage rec {
    pname = "obd";
    version = "0.7.3";
    pyproject = true;
    src = py.pkgs.fetchPypi {
      inherit pname version;
      hash = "sha256-J7jwQzdspwDtuYv1IW4pEilezeDnNbJgmZ8tnd80JSI=";
    };
    build-system = [ py.pkgs.setuptools ];
    dependencies = with py.pkgs; [ pyserial pint ];
    pythonRelaxDeps = true;
    doCheck = false;
  };
in
pkgs.mkShell {
  packages = [ (py.withPackages (ps: [ obd ps.tkinter ps.ttkbootstrap ])) ];
  shellHook = ''
    echo "Run: python obd_gui.py   (or: python obd_gui.py --demo)"
  '';
}
