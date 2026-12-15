{
  appimageTools,
  asar,
  fetchurl,
  lib,
  enableRenderOptimizations ? false,
  enableScanOptimizations ? false,
  extraFlags ? [ ],
}:
let
  pname = "token-monitor";
  inherit (import ./sources.nix) version hash;
  src = fetchurl {
    url = "https://github.com/Javis603/token-monitor/releases/download/v${version}/Token-Monitor-${version}.AppImage";
    inherit hash;
  };
  patches =
    lib.optional enableRenderOptimizations ./render.patch
    ++ lib.optional enableScanOptimizations ./scan.patch;
  contents = appimageTools.extract {
    inherit pname version src;
    postExtract = lib.optionalString (patches != [ ]) ''
      archive="$out/resources/app.asar"
      ${lib.getExe' asar "asar"} extract "$archive" app
      changed=false
      for patchFile in ${lib.escapeShellArgs patches}; do
        if patch -d app -p1 --forward --fuzz=0 --dry-run < "$patchFile"; then
          patch -d app -p1 --forward --fuzz=0 --no-backup-if-mismatch < "$patchFile"
          changed=true
        else
          echo "warning: skipping incompatible Token Monitor patch $patchFile" >&2
        fi
      done
      if $changed; then
        # Keep the original native executables and their permissions. Only
        # replace the archive after checking the new unpacked file set.
        unpack=$(find "$archive.unpacked" -type f -printf 'app/%P\n' | sort | paste -sd,)
        ${lib.getExe' asar "asar"} pack app rebuilt.asar --unpack "{$unpack}"
        diff -r "$archive.unpacked" rebuilt.asar.unpacked
        mv rebuilt.asar "$archive"
      fi
    '';
  };
  desktopExec = lib.concatStringsSep " " ([ "Exec=token-monitor" ] ++ extraFlags ++ [ "%U" ]);
in
assert lib.all (flag: builtins.match "--[a-zA-Z0-9_=.,+-]+" flag != null) extraFlags;
appimageTools.wrapAppImage {
  inherit pname version;
  src = contents;
  passthru = { inherit src contents; };

  # AppRun checks Electron sandbox availability with unshare.
  extraPkgs = pkgs: [ pkgs.util-linux ];
  extraInstallCommands = ''
    mkdir -p "$out/share/applications"
    substitute "${contents}/token-monitor.desktop" "$out/share/applications/token-monitor.desktop" \
      --replace-fail 'Exec=AppRun --no-sandbox %U' ${lib.escapeShellArg desktopExec}
    install -Dm644 "${contents}/usr/share/icons/hicolor/1024x1024/apps/token-monitor.png" \
      "$out/share/icons/hicolor/1024x1024/apps/token-monitor.png"
  '';

  meta = {
    description = "Desktop monitor for AI token usage, costs, and limits";
    homepage = "https://github.com/Javis603/token-monitor";
    license = lib.licenses.mit;
    platforms = [ "x86_64-linux" ];
    mainProgram = "token-monitor";
  };
}
