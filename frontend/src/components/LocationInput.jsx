import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, Globe2, Loader2, MapPin, X } from 'lucide-react';
import { suggestLocations } from '../services/api';

const PRESET_CITIES = [
  { label: 'Chicago, Illinois, United States', city: 'Chicago', state: 'IL', country: 'US' },
  { label: 'Minneapolis, Minnesota, United States', city: 'Minneapolis', state: 'MN', country: 'US' },
  { label: 'Denver, Colorado, United States', city: 'Denver', state: 'CO', country: 'US' },
  { label: 'Dallas, Texas, United States', city: 'Dallas', state: 'TX', country: 'US' },
  { label: 'Atlanta, Georgia, United States', city: 'Atlanta', state: 'GA', country: 'US' },
  { label: 'Los Angeles, California, United States', city: 'Los Angeles', state: 'CA', country: 'US' },
  { label: 'Seattle, Washington, United States', city: 'Seattle', state: 'WA', country: 'US' },
  { label: 'New York, New York, United States', city: 'New York', state: 'NY', country: 'US' },
  { label: 'Kansas City, Missouri, United States', city: 'Kansas City', state: 'MO', country: 'US' },
  { label: 'Memphis, Tennessee, United States', city: 'Memphis', state: 'TN', country: 'US' },
  { label: 'Detroit, Michigan, United States', city: 'Detroit', state: 'MI', country: 'US' },
  { label: 'Phoenix, Arizona, United States', city: 'Phoenix', state: 'AZ', country: 'US' },
  { label: 'Miami, Florida, United States', city: 'Miami', state: 'FL', country: 'US' },
  { label: 'Indianapolis, Indiana, United States', city: 'Indianapolis', state: 'IN', country: 'US' },
  { label: 'Coimbatore, Tamil Nadu, India', city: 'Coimbatore', state: 'Tamil Nadu', country: 'India' },
  { label: 'Chennai, Tamil Nadu, India', city: 'Chennai', state: 'Tamil Nadu', country: 'India' },
  { label: 'Bengaluru, Karnataka, India', city: 'Bengaluru', state: 'Karnataka', country: 'India' },
  { label: 'Mumbai, Maharashtra, India', city: 'Mumbai', state: 'Maharashtra', country: 'India' },
];

/**
 * City & State searchable combobox dropdown with curated freight hubs,
 * live Open-Meteo geocoding suggestions, and keyboard navigation.
 */
export default function LocationInput({
  id,
  label,
  value,
  onChange,
  placeholder,
  variant = 'origin',
  disabled = false,
  error = '',
  resolvedName = '',
}) {
  const isOrigin = variant === 'origin';
  const containerRef = useRef(null);
  const [isOpen, setIsOpen] = useState(false);
  const [remoteOptions, setRemoteOptions] = useState([]);
  const [isSearching, setIsSearching] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);

  const filteredPresets = useMemo(() => {
    const q = String(value ?? '').trim().toLowerCase();
    if (!q) {
      return PRESET_CITIES;
    }
    return PRESET_CITIES.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.city.toLowerCase().includes(q) ||
        item.state.toLowerCase().includes(q),
    );
  }, [value]);

  useEffect(() => {
    const q = String(value ?? '').trim();
    if (!isOpen || q.length < 2) {
      return undefined;
    }

    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setIsSearching(true);
      try {
        const items = await suggestLocations(q, { signal: controller.signal });
        if (!controller.signal.aborted) {
          setRemoteOptions(items);
          setIsSearching(false);
        }
      } catch (err) {
        if (err?.name !== 'AbortError') {
          setIsSearching(false);
        }
      }
    }, 240);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [value, isOpen]);

  useEffect(() => {
    const handleOutsideClick = (event) => {
      if (containerRef.current && !containerRef.current.contains(event.target)) {
        setIsOpen(false);
        setActiveIndex(-1);
      }
    };
    document.addEventListener('mousedown', handleOutsideClick);
    return () => document.removeEventListener('mousedown', handleOutsideClick);
  }, []);

  const options = useMemo(() => {
    const activeRemote = String(value ?? '').trim().length >= 2 ? remoteOptions : [];
    const seen = new Set();
    const merged = [];
    for (const item of activeRemote) {
      if (!seen.has(item.label)) {
        seen.add(item.label);
        merged.push(item);
      }
    }
    for (const preset of filteredPresets) {
      if (!seen.has(preset.label)) {
        seen.add(preset.label);
        merged.push(preset);
      }
    }
    return merged.slice(0, 12);
  }, [value, remoteOptions, filteredPresets]);

  const handleSelectOption = (option) => {
    onChange(option.label);
    setIsOpen(false);
    setActiveIndex(-1);
  };

  const handleKeyDown = (e) => {
    if (!isOpen && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      setIsOpen(true);
      return;
    }
    if (!isOpen || options.length === 0) {
      return;
    }
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((prev) => (prev + 1) % options.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((prev) => (prev <= 0 ? options.length - 1 : prev - 1));
    } else if (e.key === 'Enter' && activeIndex >= 0 && options[activeIndex]) {
      e.preventDefault();
      handleSelectOption(options[activeIndex]);
    } else if (e.key === 'Escape') {
      setIsOpen(false);
      setActiveIndex(-1);
    }
  };

  return (
    <div ref={containerRef} className="relative space-y-1">
      <div className="flex items-center justify-between gap-2">
        <label
          htmlFor={id}
          className="text-xs font-semibold text-ink"
        >
          {label}
        </label>
        {resolvedName ? (
          <span
            className="truncate max-w-[210px] text-[11px] text-ink-soft"
            title={resolvedName}
          >
            {resolvedName}
          </span>
        ) : null}
      </div>

      <div className="relative flex items-center">
        <span
          className="pointer-events-none absolute left-3 flex items-center justify-center"
          aria-hidden="true"
        >
          {isOrigin ? (
            <span className="h-2.5 w-2.5 rounded-full bg-interstate ring-4 ring-interstate/15" />
          ) : (
            <MapPin className="h-4 w-4 text-ink" />
          )}
        </span>

        <input
          id={id}
          type="text"
          role="combobox"
          aria-expanded={isOpen}
          aria-autocomplete="list"
          aria-controls={`${id}-listbox`}
          value={value}
          onFocus={() => setIsOpen(true)}
          onChange={(e) => {
            const next = e.target.value;
            onChange(next);
            if (next.trim().length < 2) {
              setRemoteOptions([]);
              setIsSearching(false);
            }
            setIsOpen(true);
            setActiveIndex(-1);
          }}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          disabled={disabled}
          autoComplete="off"
          aria-invalid={Boolean(error)}
          className={`w-full rounded-md border bg-white py-2 pl-9 pr-14 text-sm text-ink placeholder:text-ink-faint transition-colors focus:outline-none focus:ring-2 disabled:cursor-not-allowed disabled:bg-paper disabled:text-ink-soft ${
            error
              ? 'border-red-400 focus:border-red-500 focus:ring-red-500/20'
              : 'border-rule hover:border-ink-faint focus:border-interstate focus:ring-interstate/15'
          }`}
        />

        <div className="absolute right-1.5 flex items-center gap-0.5">
          {value && !disabled ? (
            <button
              type="button"
              onClick={() => {
                onChange('');
                setRemoteOptions([]);
                setIsOpen(true);
              }}
              aria-label={`Clear ${label}`}
              className="rounded p-1 text-ink-faint hover:bg-paper hover:text-ink focus:outline-none"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          ) : null}

          <button
            type="button"
            disabled={disabled}
            onClick={() => setIsOpen((prev) => !prev)}
            aria-label={`Toggle ${label} city and state dropdown`}
            title="Select city and state"
            className="rounded p-1 text-ink-faint hover:bg-paper hover:text-ink focus:outline-none disabled:opacity-40"
          >
            {isSearching ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-interstate" />
            ) : (
              <ChevronDown
                className={`h-3.5 w-3.5 transition-transform ${isOpen ? 'rotate-180' : ''}`}
              />
            )}
          </button>
        </div>
      </div>

      {isOpen && !disabled ? (
        <ul
          id={`${id}-listbox`}
          role="listbox"
          aria-label={`${label} city and state options`}
          className="custom-scrollbar absolute left-0 right-0 z-[1300] mt-1 max-h-56 overflow-y-auto rounded-xl border border-rule bg-white py-1 shadow-xl ring-1 ring-ink/5"
        >
          <li className="px-3 py-1 text-[10px] font-semibold text-ink-faint">
            {String(value ?? '').trim().length >= 2
              ? 'Matching Cities & States'
              : 'Select City & State'}
          </li>
          {options.length > 0 ? (
            options.map((opt, idx) => {
              const isHighlighted = idx === activeIndex;
              const subText = [opt.state, opt.country].filter(Boolean).join(', ');
              return (
                <li
                  key={opt.label}
                  role="option"
                  aria-selected={isHighlighted}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    handleSelectOption(opt);
                  }}
                  onMouseEnter={() => setActiveIndex(idx)}
                  className={`flex cursor-pointer items-center justify-between gap-2 px-3 py-1.5 text-xs transition-colors ${
                    isHighlighted
                      ? 'bg-interstate text-white'
                      : 'text-ink hover:bg-paper'
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <Globe2
                      className={`h-3.5 w-3.5 shrink-0 ${
                        isHighlighted ? 'text-white' : 'text-ink-faint'
                      }`}
                    />
                    <span className="truncate font-semibold">{opt.city || opt.label}</span>
                    {subText ? (
                      <span
                        className={`truncate text-[11px] ${
                          isHighlighted ? 'text-white/80' : 'text-ink-soft'
                        }`}
                      >
                        {subText}
                      </span>
                    ) : null}
                  </div>
                  {opt.timezone ? (
                    <span
                      className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] ${
                        isHighlighted
                          ? 'bg-interstate-dark text-white'
                          : 'bg-paper text-ink-soft'
                      }`}
                    >
                      {opt.timezone}
                    </span>
                  ) : null}
                </li>
              );
            })
          ) : (
            <li className="px-3 py-2 text-xs text-ink-soft">
              {isSearching
                ? 'Searching cities & states...'
                : 'No preset matches — press Analyze Routes to geocode custom address.'}
            </li>
          )}
        </ul>
      ) : null}

      {error ? (
        <p className="text-xs font-medium text-red-600" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}
