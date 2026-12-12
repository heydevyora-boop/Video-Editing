import {Config} from '@remotion/cli/config';

Config.setVideoImageFormat('jpeg');
Config.setOverwriteOutput(true);
// This container ships Chromium at a fixed path; without this Remotion tries to
// download its own and the network policy blocks it.
Config.setBrowserExecutable('/opt/pw-browsers/chromium');
