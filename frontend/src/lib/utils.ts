import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

const customTwMerge = extendTailwindMerge({
  extend: {
    classGroups: {
      "font-size": [
        {
          text: [
            "display-1",
            "heading-1",
            "heading-2",
            "heading-3",
            "heading-4",
            "body-1",
            "body-2",
            "body-3",
            "label-1",
            "label-2",
            "button-1",
            "button-2",
          ],
        },
      ],
      "text-color": [
        {
          text: [
            "primary",
            "secondary",
            "tertiary",
            "placeholder",
            "inverse",
            "brand",
            "coral",
            "success",
            "warning",
            "sky",
            "muted",
            "disabled",
          ],
        },
      ],
      shadow: [{ shadow: ["card", "tile", "sheet", "device"] }],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return customTwMerge(clsx(inputs));
}
