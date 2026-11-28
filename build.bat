@echo off
setlocal
cd /d "%~dp0"

if /I "%~1"=="standalone" (
    echo Publishing standalone Single-File Eclipse-Standalone-win-x64.exe...
    if exist "Release\_sc_stage" rmdir /s /q "Release\_sc_stage"
    dotnet publish EclipseCommand\EclipseCommand.csproj -c Release -r win-x64 --self-contained -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:EnableCompressionInSingleFile=true -p:DebugType=None -p:DebugSymbols=false -o "Release\_sc_stage"
    if errorlevel 1 exit /b %errorlevel%
    if not exist "Release" mkdir "Release"
    move /y "Release\_sc_stage\Eclipse.exe" "Release\Eclipse-Standalone-win-x64.exe" >nul
    rmdir /s /q "Release\_sc_stage"
    echo Done: Release\Eclipse-Standalone-win-x64.exe
    exit /b 0
)

echo Publishing Single-File Release\Eclipse.exe...
dotnet publish EclipseCommand\EclipseCommand.csproj -c Release -r win-x64 --no-self-contained -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:DebugType=None -p:DebugSymbols=false -o Release
if errorlevel 1 exit /b %errorlevel%
echo Done: Release\Eclipse.exe
