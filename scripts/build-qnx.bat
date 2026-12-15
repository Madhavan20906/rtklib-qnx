@echo off
rem Windows host: run after qnxsdp-env.bat. Needs git, cmake and ninja on PATH
rem (pip install cmake ninja). Usage: scripts\build-qnx.bat [x86_64|aarch64le]
setlocal enabledelayedexpansion
set ARCH=%1
if "%ARCH%"=="" set ARCH=x86_64
if "%QNX_TARGET%"=="" (echo Run qnxsdp-env.bat first & exit /b 1)
set ROOT=%~dp0..
for /f "tokens=1,2 delims==" %%a in (%ROOT%\UPSTREAM) do set %%a=%%b
set SRC=%ROOT%\rtklib-src
set TC=-DCMAKE_TOOLCHAIN_FILE=%ROOT%\qnx\qnx-%ARCH%.cmake
if not exist "%SRC%\.git" (
  git clone --quiet %url% "%SRC%" || exit /b 1
  git -C "%SRC%" checkout --quiet %commit% || exit /b 1
  for %%p in ("%ROOT%\patches\*.patch") do (echo applying %%~nxp & git -C "%SRC%" apply "%%p" || exit /b 1)
)
cmake -S "%SRC%" -B "%SRC%\build-%ARCH%" -G Ninja %TC% -DCMAKE_BUILD_TYPE=Release || exit /b 1
cmake --build "%SRC%\build-%ARCH%" || exit /b 1
cmake -S "%ROOT%\bench" -B "%ROOT%\build-bench-%ARCH%" -G Ninja %TC% -DRTKLIB_DIR="%SRC%" -DCMAKE_BUILD_TYPE=Release || exit /b 1
cmake --build "%ROOT%\build-bench-%ARCH%" || exit /b 1
set ST=%ROOT%\stage\rtklib-%ARCH%
if exist "%ST%" rmdir /s /q "%ST%"
mkdir "%ST%\bin" "%ST%\lib" "%ST%\test\utest"
for %%b in (rnx2rtkp convbin pos2kml rtkrcv str2str) do copy /y "%SRC%\bin\%%b" "%ST%\bin\" >nul
copy /y "%ROOT%\build-bench-%ARCH%\rtkbench" "%ST%\bin\" >nul
copy /y "%ROOT%\build-bench-%ARCH%\cpu_load" "%ST%\bin\" >nul
copy /y "%SRC%\lib\librtklib.so" "%ST%\lib\" >nul
for %%t in ("%SRC%\test\utest\t_*") do if /i not "%%~xt"==".c" copy /y "%%t" "%ST%\test\utest\" >nul
copy /y "%SRC%\test\utest\*.out" "%ST%\test\utest\" >nul 2>&1
xcopy /e /i /q "%SRC%\test\data" "%ST%\test\data" >nul
xcopy /e /i /q "%ROOT%\expected" "%ST%\expected" >nul
copy /y "%ROOT%\scripts\run_tests_qnx.sh" "%ST%\" >nul
copy /y "%ROOT%\scripts\bench_qnx.sh" "%ST%\" >nul
echo staged: %ST%   (scp -r it to the target, then: cd rtklib-%ARCH% ^&^& sh run_tests_qnx.sh)
