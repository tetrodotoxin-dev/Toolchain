@echo off
__FORMATTER__ --style "%~dp0__STYLE__" --compile-commands "%~dp0__COMMANDS__" %*
@exit /b %errorlevel%
