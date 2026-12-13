{
  description = "Gen Interface JP Variable";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";

    pyproject-nix = {
      url = "github:pyproject-nix/pyproject.nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    uv2nix = {
      url = "github:pyproject-nix/uv2nix";
      inputs.pyproject-nix.follows = "pyproject-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    pyproject-build-systems = {
      url = "github:pyproject-nix/build-system-pkgs";
      inputs.pyproject-nix.follows = "pyproject-nix";
      inputs.uv2nix.follows = "uv2nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    { nixpkgs, pyproject-nix, uv2nix, pyproject-build-systems, ... }:
    let
      inherit (nixpkgs) lib;
      each = lib.genAttrs [ "aarch64-darwin" "x86_64-linux" ];
      workspace = uv2nix.lib.workspace.loadWorkspace { workspaceRoot = ./.; };
      overlay = workspace.mkPyprojectOverlay { sourcePreference = "wheel"; };
      perSystem = each (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          pythonSet = (pkgs.callPackage pyproject-nix.build.packages {
            python = pkgs.python313;
          }).overrideScope (lib.composeManyExtensions [
            pyproject-build-systems.overlays.wheel
            overlay
          ]);
          env = pythonSet.mkVirtualEnv "gen-interface-jp-env" workspace.deps.all;
          sources = lib.fileset.toSource {
            root = ./.;
            fileset = lib.fileset.unions [ ./src ./vendor ./pyproject.toml ];
          };
          build = name: script: pkgs.stdenvNoCC.mkDerivation {
            pname = "gen-interface-jp-${name}";
            version = (builtins.fromTOML (builtins.readFile ./pyproject.toml)).project.version;
            src = if name == "tests" then lib.fileset.toSource {
              root = ./.;
              fileset = lib.fileset.unions [ ./src ./vendor ./pyproject.toml ./tests ];
            } else sources;
            nativeBuildInputs = [ env ];
            dontConfigure = true;
            dontFixup = true;
            buildPhase = ''
              export PYTHONPATH=$PWD/src PYTHONHASHSEED=0
              export SOURCE_DATE_EPOCH=1704067200
              jobs=$(( NIX_BUILD_CORES > 4 ? 4 : NIX_BUILD_CORES ))
              ${script}
            '';
            dontInstall = true;
          };
          variable = build "variable" ''
            python -m font.build normal --jobs "$jobs"
            python -m variable.build font --output "$out"
          '';
          webfont = build "webfont" ''
            python -m variable.build web --input ${variable} --output "$out" --jobs "$jobs"
          '';
          release = pkgs.runCommand "gen-interface-jp-variable-release" { } ''
            ${pkgs.python313}/bin/python ${./scripts/package_release.py} ${variable} ${webfont} "$out"
          '';
        in {
          packages = { inherit variable webfont release; default = webfont; };
          checks = {
            inherit release;
            lock = pkgs.runCommand "check-uv-lock" { } ''
              cp ${./pyproject.toml} pyproject.toml
              cp ${./uv.lock} uv.lock
              export UV_CACHE_DIR="$TMPDIR/uv-cache"
              ${pkgs.uv}/bin/uv lock --check --offline --python ${pkgs.python313}/bin/python
              touch "$out"
            '';
            tests = build "tests" ''
              python -m pytest -q
              touch "$out"
            '';
            fonts = build "verify" ''
              python -m variable.build check --input ${variable} --output ${webfont}
              touch "$out"
            '';
          };
          shell = pkgs.mkShell {
            packages = [ env pkgs.uv ];
            PYTHON = "${env}/bin/python";
            UV_PYTHON = pythonSet.python.interpreter;
            UV_PYTHON_DOWNLOADS = "never";
            UV_NO_SYNC = "1";
          };
        }
      );
    in {
      packages = each (system: perSystem.${system}.packages);
      checks = each (system: perSystem.${system}.checks);
      devShells = each (system: { default = perSystem.${system}.shell; });
    };
}
