"""
Launcher script for Sonara
Checks dependencies and launches the application
"""

import os
import sys
import subprocess
import importlib.util

def check_package(package_name):
    """Check if a package is installed"""
    spec = importlib.util.find_spec(package_name)
    return spec is not None

def install_requirements():
    """Install required packages"""
    print("Installing required packages...")
    try:
        # requirements.txt is looked up next to this script, and pip runs from there, never from the current folder
        app_dir = os.path.dirname(os.path.abspath(__file__))
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", os.path.join(app_dir, "requirements.txt")],
                              cwd=app_dir)
        print("✓ All packages installed successfully!")
        return True
    except subprocess.CalledProcessError:
        print("✗ Failed to install packages")
        return False

def main():
    print("=" * 50)
    print("Sonara - Launcher")
    print("=" * 50)
    print()

    # Check for required packages
    required_packages = {
        "customtkinter": "customtkinter",
        "pygame": "pygame",
        "numpy": "numpy",
        "av": "av",
        "yt-dlp": "yt_dlp",
        "pillow": "PIL",
        "mutagen": "mutagen",
        "scipy": "scipy"
    }

    missing_packages = []
    for package_name, import_name in required_packages.items():
        if not check_package(import_name):
            missing_packages.append(package_name)
            print(f"✗ {package_name} not found")
        else:
            print(f"✓ {package_name} found")

    print()

    if missing_packages:
        print(f"Missing packages: {', '.join(missing_packages)}")
        response = input("Would you like to install them now? (y/n): ")

        if response.lower() == 'y':
            if install_requirements():
                print("\nLaunching music player...")
                import music_player
                music_player.main()
            else:
                print("\nPlease install the requirements manually:")
                print("pip install -r requirements.txt")
        else:
            print("\nPlease install the requirements manually:")
            print("pip install -r requirements.txt")
    else:
        print("All dependencies satisfied!")
        print("\nLaunching music player...")
        import music_player
        music_player.main()

if __name__ == "__main__":
    main()
