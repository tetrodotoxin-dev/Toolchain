@echo off
__FORMATTER__ --style "%~dp0__STYLE__" %*
@exit /b %errorlevel%
