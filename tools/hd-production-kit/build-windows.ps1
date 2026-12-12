# Assembly host only. Use a fresh scratch path and the two pinned local archives.
param(
    [Parameter(Mandatory)][string]$PythonZip,
    [Parameter(Mandatory)][string]$ZlibSource,
    [Parameter(Mandatory)][string]$Scratch
)
$ErrorActionPreference = 'Stop'
function Check-Exit {
    if ($LASTEXITCODE -ne 0) { throw "Command exited $LASTEXITCODE" }
}
if ((Get-FileHash $PythonZip).Hash -ne '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3' -or
    (Get-FileHash $ZlibSource).Hash -ne '9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23') {
    throw 'Restore the pinned Python and zlib archives before assembly'
}
$base = (New-Item -ItemType Directory -Path $Scratch).FullName
tar -xf $ZlibSource -C $base
Check-Exit
$common = @('-G', 'Visual Studio 17 2022', '-A', 'x64',
            '-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded', '-DCMAKE_POLICY_VERSION_MINIMUM=3.15',
            '-DCMAKE_POLICY_DEFAULT_CMP0091=NEW')
cmake -S "$base/zlib-1.3.1" -B "$base/z" @common -DZLIB_BUILD_EXAMPLES=OFF
Check-Exit
cmake --build "$base/z" --config Release --target zlibstatic
Check-Exit
Copy-Item "$base/zlib-1.3.1/zlib.h" "$base/z/zlib.h"
cmake -S "$PSScriptRoot/../worlded" -B "$base/native" @common -DBUILD_TESTING=OFF -DARC_HD_WINDOWS_KIT=ON `
    "-DZLIB_LIBRARY=$base/z/Release/zlibstatic.lib" "-DZLIB_INCLUDE_DIR=$base/z"
Check-Exit
cmake --build "$base/native" --config Release --target arc-hd
Check-Exit
$receipt = python "$PSScriptRoot/assemble.py" "$base/native" "$base/kit" --python-zip $PythonZip --zlib-source $ZlibSource
Check-Exit
Write-Output $receipt
$pin = ($receipt | ConvertFrom-Json).lock_sha256
& "$base/kit/runtime/python.exe" -I -B "$base/kit/smoke.py" --lock-sha256 $pin
Check-Exit
