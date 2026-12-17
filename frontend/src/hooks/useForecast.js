import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

const MIN_HOUR = 0;
const MAX_HOUR = 48;
const BASE_HOURS_PER_SECOND = 2;

function clampHour(hour) {
  if (!Number.isFinite(hour)) return MIN_HOUR;
  return Math.min(MAX_HOUR, Math.max(MIN_HOUR, hour));
}

function clampIntensity(value) {
  if (!Number.isFinite(value)) return 0;
  return Math.min(1, Math.max(0, value));
}

function getFrameByHour(frames, hourOffset) {
  if (!Array.isArray(frames) || frames.length === 0) return null;
  const direct = frames[hourOffset];
  if (
    direct &&
    ((direct.hour === undefined && direct.hour_offset === undefined) ||
      direct.hour === hourOffset ||
      direct.hour_offset === hourOffset)
  ) {
    return direct;
  }
  return (
    frames.find(
      (frame) => frame && (frame.hour === hourOffset || frame.hour_offset === hourOffset),
    ) ?? null
  );
}

function extractCoordAndIntensity(point, layerMode) {
  if (!point) return null;

  if (Array.isArray(point)) {
    const lat = Number(point[0]);
    const lon = Number(point[1]);
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
    const raw = point[2] ?? 0;
    return [lat, lon, clampIntensity(Number(raw))];
  }

  const lat = Number(point.lat ?? point.latitude);
  const lon = Number(point.lon ?? point.lng ?? point.longitude);
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;

  let rawIntensity;
  if (point.intensities && typeof point.intensities === 'object') {
    rawIntensity = point.intensities[layerMode];
  }

  if (rawIntensity === undefined || rawIntensity === null) {
    if (layerMode === 'wind') {
      rawIntensity =
        point.wind ??
        point.wind_intensity ??
        (point.wind_mph !== undefined && point.wind_mph !== null
          ? Number(point.wind_mph) / 55
          : 0);
    } else if (layerMode === 'rain') {
      rawIntensity =
        point.rain ??
        point.rain_intensity ??
        (point.rain_in_hr !== undefined && point.rain_in_hr !== null
          ? Number(point.rain_in_hr) / 1.0
          : 0);
    } else if (layerMode === 'snow') {
      rawIntensity =
        point.snow ??
        point.snow_intensity ??
        (point.snow_in_hr !== undefined && point.snow_in_hr !== null
          ? Number(point.snow_in_hr) / 3.0
          : 0);
    } else {
      rawIntensity =
        point.combined ??
        point.combined_intensity ??
        point.risk_intensity ??
        point.intensity ??
        point.score ??
        0;
    }
  }

  const intensity = clampIntensity(Number(rawIntensity));
  if (intensity <= 0) return null;
  return [lat, lon, intensity];
}

function extractRawPointsList(frame, layerMode) {
  if (!frame || frame.available === false) return [];
  if (Array.isArray(frame.points)) return frame.points;
  if (Array.isArray(frame[layerMode])) return frame[layerMode];
  return [];
}

function extractFrameLatLngs(frame, coordinates, layerMode) {
  if (!frame || frame.available === false) return [];

  if (Array.isArray(frame[layerMode]) && Array.isArray(coordinates)) {
    const values = frame[layerMode];
    const len = Math.min(values.length, coordinates.length);
    const result = [];
    for (let i = 0; i < len; i += 1) {
      const coord = coordinates[i];
      const raw = values[i];
      if (!Array.isArray(coord) || raw === null || raw === undefined) continue;
      const lat = Number(coord[0]);
      const lon = Number(coord[1]);
      const num = Number(raw);
      if (!Number.isFinite(lat) || !Number.isFinite(lon) || !Number.isFinite(num)) continue;
      const intensity =
        layerMode === 'combined'
          ? clampIntensity(Math.max(0.18, num))
          : clampIntensity(num);
      if (intensity > 0) {
        result.push([lat, lon, intensity]);
      }
    }
    return result;
  }

  const rawPoints = extractRawPointsList(frame, layerMode);
  const result = [];
  for (let i = 0; i < rawPoints.length; i += 1) {
    const parsed = extractCoordAndIntensity(rawPoints[i], layerMode);
    if (parsed) result.push(parsed);
  }
  return result;
}

function parseAllPointsForInterpolation(frame, coordinates, layerMode) {
  if (!frame || frame.available === false) return [];

  if (Array.isArray(frame[layerMode]) && Array.isArray(coordinates)) {
    const values = frame[layerMode];
    const len = Math.min(values.length, coordinates.length);
    const parsed = [];
    for (let i = 0; i < len; i += 1) {
      const coord = coordinates[i];
      const raw = values[i];
      if (!Array.isArray(coord) || raw === null || raw === undefined) continue;
      const lat = Number(coord[0]);
      const lon = Number(coord[1]);
      const num = Number(raw);
      if (!Number.isFinite(lat) || !Number.isFinite(lon) || !Number.isFinite(num)) continue;
      const intensity =
        layerMode === 'combined'
          ? clampIntensity(Math.max(0.18, num))
          : clampIntensity(num);
      parsed.push([lat, lon, intensity]);
    }
    return parsed;
  }

  const rawPoints = extractRawPointsList(frame, layerMode);
  const parsed = [];
  for (let i = 0; i < rawPoints.length; i += 1) {
    const item = rawPoints[i];
    if (!item) continue;
    const lat = Number(Array.isArray(item) ? item[0] : (item.lat ?? item.latitude));
    const lon = Number(Array.isArray(item) ? item[1] : (item.lon ?? item.lng ?? item.longitude));
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue;
    const withIntensity = extractCoordAndIntensity(item, layerMode);
    parsed.push([lat, lon, withIntensity ? withIntensity[2] : 0]);
  }
  return parsed;
}

function interpolateFramePoints(frameA, frameB, coordinates, t, layerMode) {
  const pointsA = parseAllPointsForInterpolation(frameA, coordinates, layerMode);
  const pointsB = parseAllPointsForInterpolation(frameB, coordinates, layerMode);

  if (pointsA.length === 0 && pointsB.length === 0) return [];

  const aligned =
    pointsA.length === pointsB.length &&
    pointsA.every(
      (pt, idx) =>
        Math.abs(pt[0] - pointsB[idx][0]) < 1e-4 &&
        Math.abs(pt[1] - pointsB[idx][1]) < 1e-4,
    );

  const result = [];
  if (aligned) {
    for (let i = 0; i < pointsA.length; i += 1) {
      const val = clampIntensity(pointsA[i][2] + (pointsB[i][2] - pointsA[i][2]) * t);
      if (val > 0) {
        result.push([pointsA[i][0], pointsA[i][1], val]);
      }
    }
    return result;
  }

  const mapB = new Map();
  for (let i = 0; i < pointsB.length; i += 1) {
    const key = `${pointsB[i][0].toFixed(4)},${pointsB[i][1].toFixed(4)}`;
    mapB.set(key, pointsB[i]);
  }

  const seen = new Set();
  for (let i = 0; i < pointsA.length; i += 1) {
    const ptA = pointsA[i];
    const key = `${ptA[0].toFixed(4)},${ptA[1].toFixed(4)}`;
    seen.add(key);
    const ptB = mapB.get(key);
    const valB = ptB ? ptB[2] : 0;
    const val = clampIntensity(ptA[2] + (valB - ptA[2]) * t);
    if (val > 0) {
      result.push([ptA[0], ptA[1], val]);
    }
  }

  for (const [key, ptB] of mapB.entries()) {
    if (seen.has(key)) continue;
    const val = clampIntensity(ptB[2] * t);
    if (val > 0) {
      result.push([ptB[0], ptB[1], val]);
    }
  }

  return result;
}

/**
 * Manages 0-48h weather forecast playback, layer selection, and frame interpolation.
 */
export function useForecast(heatmap) {
  const [currentHour, setCurrentHourState] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [layerMode, setLayerMode] = useState('combined');
  const [showHeatmap, setShowHeatmap] = useState(true);

  const rafRef = useRef(null);
  const lastTimestampRef = useRef(null);
  const prevHeatmapRef = useRef(heatmap);
  const hourRef = useRef(currentHour);

  useEffect(() => {
    hourRef.current = currentHour;
  }, [currentHour]);

  useEffect(() => {
    if (prevHeatmapRef.current !== heatmap) {
      prevHeatmapRef.current = heatmap;
      setIsPlaying(false);
      setCurrentHourState(0);
    }
  }, [heatmap]);

  const setCurrentHour = useCallback((nextValue) => {
    setCurrentHourState((prev) => {
      const resolved = typeof nextValue === 'function' ? nextValue(prev) : nextValue;
      const clamped = clampHour(Number(resolved));
      hourRef.current = clamped;
      return clamped;
    });
  }, []);

  const stepHour = useCallback((delta) => {
    setIsPlaying(false);
    setCurrentHourState((prev) => {
      const next = clampHour(Math.round(prev) + delta);
      hourRef.current = next;
      return next;
    });
  }, []);

  const togglePlay = useCallback(() => {
    if (isPlaying) {
      setIsPlaying(false);
      return;
    }
    if (hourRef.current >= MAX_HOUR) {
      hourRef.current = MIN_HOUR;
      setCurrentHourState(MIN_HOUR);
    }
    setIsPlaying(true);
  }, [isPlaying]);

  useEffect(() => {
    if (!isPlaying) {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
      lastTimestampRef.current = null;
      return undefined;
    }

    const tick = (now) => {
      if (lastTimestampRef.current === null) {
        lastTimestampRef.current = now;
      }
      const deltaSeconds = Math.min((now - lastTimestampRef.current) / 1000, 0.1);
      lastTimestampRef.current = now;

      const next = hourRef.current + deltaSeconds * BASE_HOURS_PER_SECOND * speed;
      if (next >= MAX_HOUR) {
        hourRef.current = MAX_HOUR;
        setCurrentHourState(MAX_HOUR);
        setIsPlaying(false);
        rafRef.current = null;
        return;
      }

      // Keep the precise value in a ref, but only publish state when it moves
      // to a new 0.1 step (matches the slider's step) so the thumb and map
      // don't re-render 60x/sec or snap back and forth.
      const prevPublished = Math.round(hourRef.current * 10);
      hourRef.current = next;
      const quantized = Math.round(next * 10);
      if (quantized !== prevPublished) {
        setCurrentHourState(quantized / 10);
      }
      rafRef.current = requestAnimationFrame(tick);
    };

    rafRef.current = requestAnimationFrame(tick);

    return () => {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
      lastTimestampRef.current = null;
    };
  }, [isPlaying, speed]);

  const frames = heatmap?.frames;
  const coordinates = heatmap?.coordinates;
  const roundedHour = Math.round(clampHour(currentHour));

  const currentFrame = useMemo(
    () => getFrameByHour(frames, roundedHour),
    [frames, roundedHour],
  );

  const interpolatedPoints = useMemo(() => {
    if (!Array.isArray(frames) || frames.length === 0) return [];
    if (!currentFrame || currentFrame.available === false) return [];

    const clamped = clampHour(currentHour);
    const floorH = Math.floor(clamped);
    const ceilH = Math.ceil(clamped);
    const t = clamped - floorH;

    const frameA = getFrameByHour(frames, floorH);
    if (floorH === ceilH || t === 0) {
      return extractFrameLatLngs(frameA, coordinates, layerMode);
    }

    const frameB = getFrameByHour(frames, ceilH);
    if (frameA && frameA.available !== false && frameB && frameB.available !== false) {
      return interpolateFramePoints(frameA, frameB, coordinates, t, layerMode);
    }

    return extractFrameLatLngs(currentFrame, coordinates, layerMode);
  }, [frames, coordinates, currentFrame, currentHour, layerMode]);

  return {
    currentHour,
    setCurrentHour,
    isPlaying,
    togglePlay,
    stepHour,
    speed,
    setSpeed,
    layerMode,
    setLayerMode,
    showHeatmap,
    setShowHeatmap,
    currentFrame,
    interpolatedPoints,
    heatmapLabel: heatmap?.label || null,
  };
}
