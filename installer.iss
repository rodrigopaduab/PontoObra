; Instalador do PontoObra (Inno Setup 6).  Gerado pelo GitHub Actions:  ISCC /DVersao=1.0.0 installer.iss
#ifndef Versao
  #define Versao "1.0.0"
#endif

[Setup]
AppId={{A6C1E3B2-7D44-4F1A-9C3E-2B5D8E9F1A07}
AppName=PontoObra
AppVersion={#Versao}
AppVerName=PontoObra {#Versao}
AppPublisher=Rodrigo Pádua
DefaultDirName={localappdata}\Programs\PontoObra
DefaultGroupName=PontoObra
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=PontoObra-Setup-{#Versao}
SetupIconFile=icone.ico
UninstallDisplayIcon={app}\PontoObra.exe
UninstallDisplayName=PontoObra
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; limpa as bibliotecas da versão anterior antes de copiar as novas
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\PontoObra\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\PontoObra"; Filename: "{app}\PontoObra.exe"
Name: "{autodesktop}\PontoObra"; Filename: "{app}\PontoObra.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PontoObra.exe"; Description: "{cm:LaunchProgram,PontoObra}"; Flags: nowait postinstall skipifsilent
; na atualização automática (modo silencioso) o programa abre sozinho ao terminar
Filename: "{app}\PontoObra.exe"; Flags: nowait; Check: WizardSilent

; Os dados (ponto.db) ficam em %LOCALAPPDATA%\PontoObra e não são apagados nem na desinstalação.
