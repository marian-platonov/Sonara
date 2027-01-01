(function () {
    var navHTML = `
    <nav>
      <ul class="nav-menu nav-center">
        <li><a href="home.html">Home</a></li>
        <li><a href="release_notes.html">Release Notes</a></li>
        <li><a href="player.html">Player  <i class="arrow down"></i></a>
          <ul>
            <li><a href="player.html#adding_music">Adding music</a></li>
            <li><a href="player.html#video">Playing video files</a></li>
            <li><a href="player.html#open_with">Opening from Windows</a></li>
            <li><a href="player.html#playback">Playback controls</a></li>
            <li><a href="player.html#playlist">Playlist</a></li>
            <li><a href="player.html#right_click_menu">Right-click menu</a></li>
            <li><a href="player.html#rename">Renaming a song</a></li>
            <li><a href="player.html#shortcuts">Keyboard shortcuts</a></li>
            <li><a href="player.html#visualization">Visualization and Full Screen</a></li>
            <li><a href="player.html#copy_save_image">Copy or save the picture</a></li>
            <li><a href="player.html#lyrics">Lyrics</a></li>
            <li><a href="player.html#track_information">Track information</a></li>
          </ul>
        </li>
        <li><a href="visualizations.html">Visualizations  <i class="arrow down"></i></a>
          <ul>
            <li><a href="visualizations.html#waveform">Waveform</a></li>
            <li><a href="visualizations.html#amplitude">Amplitude</a></li>
            <li><a href="visualizations.html#spectrum">Spectrum</a></li>
            <li><a href="visualizations.html#bars">Bars</a></li>
            <li><a href="visualizations.html#earth">Solar system</a></li>
            <li><a href="visualizations.html#equalizer">Equalizer</a></li>
            <li><a href="visualizations.html#matrix">Matrix</a></li>
            <li><a href="visualizations.html#bubbles">Bubbles</a></li>
            <li><a href="visualizations.html#space">Space</a></li>
            <li><a href="visualizations.html#rain">Rain</a></li>
          </ul>
        </li>
        <li><a href="settings.html">Settings  <i class="arrow down"></i></a>
          <ul>
            <li><a href="settings.html#general">General</a></li>
            <li><a href="settings.html#file_locations">File Locations</a></li>
            <li><a href="settings.html#playlist_management">Playlist Management</a></li>
            <li><a href="settings.html#keyboard_shortcuts">Keyboard Shortcuts</a></li>
          </ul>
        </li>
        <li><a href="home.html#tools">Tools  <i class="arrow down"></i></a>
          <ul>
            <li><a href="audio_extractor.html">Audio Extractor</a></li>
            <li><a href="audio_converter.html">Audio File Converter</a></li>
            <li><a href="media_downloader.html">Media Downloader</a></li>
          </ul>
        </li>
        <li><a href="troubleshooting.html">Troubleshooting  <i class="arrow down"></i></a>
          <ul>
            <li><a href="troubleshooting.html#logs">The log file</a></li>
            <li><a href="troubleshooting.html#start">Sonara does not start</a></li>
            <li><a href="troubleshooting.html#no_sound">No sound</a></li>
            <li><a href="troubleshooting.html#m4a">M4A / AAC does not play</a></li>
            <li><a href="troubleshooting.html#playlist_lost">Playlist or settings not remembered</a></li>
            <li><a href="troubleshooting.html#lyrics">Lyrics are not found</a></li>
            <li><a href="troubleshooting.html#performance">Visualizations are choppy</a></li>
            <li><a href="troubleshooting.html#help_not_opening">Help does not open</a></li>
            <li><a href="troubleshooting.html#extractor">Audio Extractor problems</a></li>
            <li><a href="troubleshooting.html#downloader">YouTube and Media Downloader problems</a></li>
            <li><a href="troubleshooting.html#converter">Audio File Converter problems</a></li>
            <li><a href="troubleshooting.html#reset">Default settings</a></li>
          </ul>
        </li>
      </ul>
    </nav>`;

    var header = document.getElementById('site-header');
    if (!header) { header = document.querySelector('header'); }
    if (!header) { return; }

    header.innerHTML = navHTML;

    // Set nav-active on the top-level link of the current page.
    // The tools are sub-pages of the Tools menu.
    var currentPage = window.location.pathname.split('/').pop() || 'home.html';
    var topLevel = {
        'home.html': 'home.html',
        'release_notes.html': 'release_notes.html',
        'player.html': 'player.html',
        'visualizations.html': 'visualizations.html',
        'settings.html': 'settings.html',
        'audio_extractor.html': 'home.html#tools',
        'audio_converter.html': 'home.html#tools',
        'media_downloader.html': 'home.html#tools',
        'troubleshooting.html': 'troubleshooting.html'
    };
    var activeHref = topLevel[currentPage] || 'home.html';

    header.querySelectorAll('nav > ul > li > a').forEach(function (link) {
        if (link.getAttribute('href') === activeHref) {
            link.classList.add('nav-active');
        }
    });
})();
