import React from "react";
import {Composition} from "remotion";
import {Captions} from "./Captions";

export const RemotionRoot: React.FC = () => (
  <Composition
    id="captions"
    component={Captions}
    durationInFrames={626}
    fps={30}
    width={1080}
    height={1920}
  />
);
