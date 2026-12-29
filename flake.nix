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
          # Changes to the web split and benchmarks do not invalidate the TTF.
          fontFiles = [
            ./src/font ./src/variable ./src/parallel.py ./src/project_metadata.py
            ./vendor/fonts ./pyproject.toml
          ];
          webFiles = fontFiles ++ [ ./src/webfont ./vendor/nam-files ];
          build = name: script: pkgs.stdenvNoCC.mkDerivation {
            pname = "gen-interface-jp-${name}";
            version = (builtins.fromTOML (builtins.readFile ./pyproject.toml)).project.version;
            src = lib.fileset.toSource {
              root = ./.;
              fileset = lib.fileset.unions (
                if lib.elem name [ "masters" "precision-masters" "unmapped" "variable" ] then fontFiles
                else if name == "mapped" then fontFiles ++ [
                  ./src/webfont/__init__.py ./src/webfont/advances.py ./src/webfont/coverage.py
                ]
                else webFiles ++ lib.optionals (name == "tests") [ ./tests ./benchmarks ./scripts/package_release.py ]
              );
            };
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
          mkMasters = name: flags: build name ''
            python -m font.build all ${flags} --jobs "$jobs"
            mv dist/ttf "$out"
          '';
          masters = mkMasters "masters" "";
          precisionMasters = mkMasters "precision-masters" "--precise";
          mkVariable = name: inputs: flags: build name ''
            mkdir -p dist
            ln -s ${inputs} dist/ttf
            python -m variable.build font ${flags} --output "$out"
          '';
          # Web Latin and the reference split need the original, unmapped axis.
          unmapped = mkVariable "unmapped" masters "";
          mapped = mkVariable "mapped" precisionMasters "--mapped";
          variable = build "variable" ''
            python -m variable.desktop --mapped-input ${mapped} --output "$out"
          '';
          webInputs = "--input ${unmapped} --mapped-input ${mapped}";
          checkInputs = "--input ${variable} --mapped-input ${mapped}";
          webfont = build "webfont" ''
            python -m variable.build web ${webInputs} --output "$out" --jobs "$jobs"
          '';
          webfont-lite = build "webfont-lite" ''
            python -m variable.build web --lite ${webInputs} --output "$out" --jobs "$jobs"
          '';
          reference = build "webfont-reference" ''
            python -m variable.build web --reference --input ${unmapped} --output "$out" --jobs "$jobs"
            python -m variable.build check --reference --input ${unmapped} --output "$out"
          '';
          benchmark = pkgs.runCommand "gen-interface-jp-benchmark" { } ''
            ${env}/bin/python ${./benchmarks/benchmark.py} \
              --reference ${reference} --webfont ${webfont} \
              --samples ${./benchmarks/samples.json} --output "$out"
            ${env}/bin/python ${./benchmarks/benchmark.py} \
              --reference ${webfont} --webfont ${webfont-lite} \
              --samples ${./benchmarks/samples.json} --output "$out/lite"
          '';
          # Launch the host's browser at run time, outside the Nix build sandbox.
          browserSource = lib.fileset.toSource { root = ./.; fileset = ./benchmarks; };
          browserTools = [ pkgs.nodejs_24 pkgs.openssl pkgs.nss.tools ];
          browser-benchmark = pkgs.writeShellApplication {
            name = "browser-benchmark";
            runtimeInputs = browserTools;
            text = ''
              export PYTHONPATH=${browserSource}
              exec ${env}/bin/python -P -m benchmarks.browser \
                --webfont ${webfont} --lite ${webfont-lite} "$@"
            '';
          };
          release = pkgs.runCommand "gen-interface-jp-variable-release" { } ''
            ${pkgs.python313}/bin/python ${./scripts/package_release.py} ${variable} ${webfont} ${webfont-lite} "$out"
          '';
        in {
          packages = {
            inherit variable webfont webfont-lite release benchmark browser-benchmark;
            webfont-reference = reference;
            default = webfont;
          };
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
              ${pkgs.nodejs_24}/bin/node tests/test_server.mjs
              touch "$out"
            '';
            fonts-lite = build "verify-lite" ''
              python -m variable.build check --lite ${checkInputs} --output ${webfont-lite}
              touch "$out"
            '';
            fonts = build "verify" ''
              mkdir -p dist
              ln -s ${masters} dist/ttf
              python ${./scripts/check_masters.py} ${unmapped}
              unlink dist/ttf
              ln -s ${precisionMasters} dist/ttf
              python ${./scripts/check_masters.py} ${mapped} ${variable}
              python -m variable.build check ${checkInputs} --output ${webfont}
              python ${./scripts/check_pnwd.py} ${variable} ${webfont} ${webfont-lite}
              touch "$out"
            '';
          };
          shell = pkgs.mkShell {
            packages = [ env pkgs.uv ] ++ browserTools;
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
