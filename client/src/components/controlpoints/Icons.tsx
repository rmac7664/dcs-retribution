import { ControlPoint } from "../../api/_liberationApi";
import { Icon, IconOptions, Point } from "leaflet";
import ms from "milsymbol";
import { healthBarSvg } from "../health/health";

export class ControlPointIcon extends Icon {
  constructor(
    readonly controlPointId: string,
    options: IconOptions,
  ) {
    super(options);
  }
}

export const iconForControlPoint = (cp: ControlPoint) => {
  const options = {
    size: 24,
    colorMode: "Dark",
  };
  const symbol = new ms.Symbol(cp.sidc, options);
  const anchor = symbol.getAnchor();
  return new ControlPointIcon(cp.id, {
    iconUrl:
      "data:image/svg+xml;charset=utf-8," +
      encodeURIComponent(healthBarSvg(symbol.asSVG(), cp.health)),
    iconAnchor: new Point(anchor.x, anchor.y),
  });
};
