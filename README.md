# SIP IVR Caller

A desktop-based SIP IVR dialer application built with Python and Tkinter. It provides SIP registration, automated outbound calling, IVR audio playback, DTMF detection, webhook-based SMS notifications, call recording, and real-time call monitoring through a modern desktop interface.

## Features

* **SIP Integration:** Connect to a SIP server using SIP registration.
* **Automated Outbound Calling:** Initiate calls using a manually entered phone number list or imported TXT/CSV files.
* **Sequential & Concurrent Dialing:** Choose between sequential and concurrent calling modes.
* **IVR Audio Playback:** Play custom MP3 or WAV audio during calls.
* **DTMF Detection:** Detect keypad inputs from callers and trigger configured actions.
* **SMS Notifications:** Send SMS notifications through a configurable webhook.
* **Call Recording:** Automatically record call audio and save recordings in WAV or MP3 format.
* **Audio Processing:** Adjust audio gain, apply automatic normalization, and use a limiter.
* **Call Monitoring:** Track answered calls, DTMF inputs, and recording history.
* **Data Export:** Export call and DTMF history to CSV.
* **SQLite Database:** Store SIP settings, call history, DTMF events, and recording information locally.
* **Modern GUI:** Dark and light themes with a desktop interface built using Tkinter.

## Screenshots

<img width="1139" height="801" alt="image" src="https://github.com/user-attachments/assets/f1a513cb-bbb0-4023-83c4-3e3d5c9344de" />
<img width="1131" height="809" alt="image" src="https://github.com/user-attachments/assets/32d4ace4-955d-4283-8bec-0d8d9ebf2847" />
<img width="1138" height="801" alt="image" src="https://github.com/user-attachments/assets/02b5c1e0-1400-47e7-a925-3dc1bcc3cc57" />


## Requirements

* Python 3.10 or newer
* A SIP server or SIP provider account
* A configured SMS webhook endpoint (if SMS functionality is required)
* FFmpeg (optional, for MP3 conversion and additional audio processing)
* Miniaudio (optional, for MP3 decoding)

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/codedByCan/SIP_IVR_Caller.git
cd SIP_IVR_Caller

```

### 2. Install optional dependencies

```bash
pip install miniaudio

```

FFmpeg is optional but recommended for MP3 conversion and audio handling.

Download FFmpeg from: [https://ffmpeg.org/download.html](https://ffmpeg.org/download.html)

Make sure FFmpeg is available in your system PATH.

### 3. Run the application

```bash
python sip_ivr_dialer.py

```

The application automatically creates its SQLite database (`sip_ivr_dialer.db`) when launched.

## Configuration

Before starting, configure your SIP connection through the application settings.

### SIP Settings

Configure the following parameters:

| Parameter | Description |
| --- | --- |
| **SIP Server** | SIP server hostname or IP address |
| **SIP Port** | SIP server port (default: 5060) |
| **Username** | SIP authentication username |
| **Password** | SIP authentication password |
| **Target DTMF** | DTMF digit used to trigger the configured action |
| **Concurrent Limit** | Maximum configured concurrent call limit |

### SMS Settings

The application supports webhook-based SMS notifications.

Available configuration options include:

* **SMS trigger mode:**
* `dtmf`: Trigger SMS after the configured DTMF input.
* `answered`: Trigger SMS when a call is answered.


* **SMS message template**
* **SMS webhook URL**
* **SMS API token**

The webhook endpoint must be compatible with the application's expected request format and your SMS provider.

## Usage

### 1. Configure SIP

* Open the application.
* Navigate to the settings section.
* Enter your SIP server credentials.
* Configure the desired calling and SMS parameters.
* Save your settings.
* Connect to the SIP server.

### 2. Prepare IVR Audio

* Select an MP3 or WAV audio file.
* Adjust the audio gain if necessary.
* Enable automatic normalization and limiter processing if desired.
* The application processes the audio for SIP-compatible playback.

### 3. Import Phone Numbers

You can enter phone numbers manually or import them from a TXT/CSV file.

Example:

```text
+12025550101
+12025550102
+12025550103

```

### 4. Start Calling

Choose your preferred calling mode:

* **Sequential:** Process phone numbers one by one.
* **Concurrent:** Process multiple calls according to the configured concurrency limit.

Click **Start Calling** to begin the campaign.

Use the **Stop** button to request campaign termination.

### 5. Monitor Calls

The application provides dedicated sections for:

* Answered calls
* DTMF events
* Call recordings
* Live event logs

You can refresh records, export supported history tables to CSV, and listen to saved recordings.

## Project Structure

```text
SIP_IVR_Caller/
│
├── sip_ivr_dialer.py    # Main application
├── sip_ivr_dialer.db    # SQLite database (created automatically)
├── recordings/          # Call recordings (created automatically)
└── README.md

```

## Database

The application uses SQLite for local data persistence.

Main database tables:

| Table | Description |
| --- | --- |
| `sip_settings` | SIP, SMS, UI, and audio settings |
| `answered_calls` | Answered call history |
| `dtmf_presses` | Detected DTMF events |
| `call_recordings` | Recording metadata and file paths |

## Audio Processing

The application includes built-in audio processing functionality:

* G.711 μ-law encoding and decoding
* PCM16 audio processing
* Audio gain adjustment (-12 dB to +24 dB)
* Automatic normalization
* Limiter processing
* WAV recording
* Optional MP3 conversion using FFmpeg

## Security & Responsible Use

* Use the application only with SIP accounts and infrastructure you are authorized to operate.
* Obtain appropriate consent before placing automated calls or recording conversations.
* Comply with applicable telecommunications, privacy, and data protection regulations.
* Protect SIP credentials and SMS API tokens.
* Restrict access to call recordings and locally stored database files.
* Do not use the application for unsolicited calls, spam, or deceptive activities.

## Troubleshooting

### SIP connection fails

* Verify the SIP server address and port.
* Check your authentication credentials.
* Ensure the SIP server is reachable.
* Check firewall and network configuration.

### MP3 audio cannot be loaded

* Install Miniaudio using `pip install miniaudio`.
* Alternatively, install FFmpeg or use a supported WAV file.

### MP3 recordings are not generated

* Verify that FFmpeg is installed and available in PATH.
* WAV recording is used as a fallback.

### SMS notifications are not delivered

* Verify the webhook URL.
* Check the API token.
* Ensure the SMS provider accepts the webhook request format.

## Technologies

* Python
* Tkinter / ttk
* SQLite
* SIP
* RTP
* G.711 μ-law
* PCM16
* FFmpeg (optional)
* Miniaudio (optional)
* Threading

## License

No license has been specified for this repository yet. Please contact the repository owner regarding usage, modification, and distribution permissions.

## Author

codedByCan

GitHub: [https://github.com/codedByCan](https://github.com/codedByCan)

## Contributing

Contributions, bug reports, and feature suggestions are welcome.

Feel free to open an issue or submit a pull request.

If you find this project useful, consider giving the repository a ⭐ on GitHub.
