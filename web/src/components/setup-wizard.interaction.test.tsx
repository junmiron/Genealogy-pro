/** Setup wizard / AI settings interactions: choices, notices, consent, write-only key, i18n. */

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    fetchSetupStatus: vi.fn(),
    saveSetupChoice: vi.fn(),
    saveCloudSetup: vi.fn(),
    fetchSetupModels: vi.fn(),
    startModelDownload: vi.fn(),
    cancelModelDownload: vi.fn(),
  };
});

import * as api from "../lib/api";
import type { SetupRuntime, SetupStatus } from "../lib/api";
import { LocaleProvider } from "../lib/i18n";
import { AiSetupDialog, formatBytes } from "./setup-wizard";

const SECRET = "sk-setup-secret-12345";

const GEMMA = {
  id: "gemma-3-4b-it",
  family: "gemma",
  display_name: "Gemma 3 4B IT",
  repo: "ggml-org/gemma-3-4b-it-GGUF",
  revision: "abc",
  license: "Gemma Terms of Use",
  license_url: "https://ai.google.dev/gemma/terms",
  context: 4096,
  total_bytes: 3_000_000_000,
  files: [],
  rank: 1,
  cpu_opt_in: true,
  required_vram_bytes: 0,
  fits: false,
};

const QWEN = {
  ...GEMMA,
  id: "qwen3-vl-30b-a3b-instruct",
  family: "qwen",
  display_name: "Qwen3-VL 30B A3B",
  license: "Apache-2.0",
  context: 16384,
  total_bytes: 18_000_000_000,
  rank: 5,
  cpu_opt_in: false,
  fits: false,
};

function runtime(overrides: Partial<SetupRuntime> = {}): SetupRuntime {
  return {
    state: "not_installed",
    backend: null,
    model_id: null,
    context: null,
    port: null,
    download_entry: null,
    bytes_received: 0,
    total_bytes: 0,
    reason: null,
    guidance: null,
    ...overrides,
  };
}

function baseStatus(overrides: Partial<SetupStatus> = {}): SetupStatus {
  const status: SetupStatus = {
    setup_choice: null,
    needs_setup: true,
    library_dir: "C:\\Users\\Ada\\Documents\\Genealogy Pro",
    settings: {
      schema: 1,
      setup_choice: null,
      library_dir: "C:\\Users\\Ada\\Documents\\Genealogy Pro",
      cloud: { base_url: "", model: "", has_key: false },
      local: { model_id: null, context: null },
    },
    cloud: { base_url: "", model: "", has_key: false },
    local: { model_id: null, context: null },
    runtime: runtime(),
    hardware: {
      gpus: [],
      ram_bytes: 32 * 1024 ** 3,
      usable_vram_bytes: 0,
      usable_gpu: null,
      note: null,
    },
    models: [GEMMA, QWEN],
    recommendation: {
      default: GEMMA.id,
      alternatives: [],
      cpu_opt_in: null,
      context: 8192,
      cpu_opt_in_context: 4096,
      reason: null,
    },
    ...overrides,
  };
  return status;
}

function renderDialog(locale: "es" | "en" = "en", props: Partial<{ onComplete: (c: string) => void; onClose: () => void }> = {}) {
  const onClose = props.onClose ?? vi.fn();
  const onComplete = props.onComplete ?? vi.fn();
  const view = render(
    <LocaleProvider initialLocale={locale}>
      <AiSetupDialog open onClose={onClose} onComplete={onComplete} />
    </LocaleProvider>
  );
  return { ...view, onClose, onComplete };
}

beforeEach(() => {
  vi.mocked(api.fetchSetupStatus).mockReset();
  vi.mocked(api.saveSetupChoice).mockReset();
  vi.mocked(api.saveCloudSetup).mockReset();
  vi.mocked(api.startModelDownload).mockReset();
  vi.mocked(api.cancelModelDownload).mockReset();
});

afterEach(cleanup);

describe("AiSetupDialog first-run choices", () => {
  it("shows the data-location notice, library path and all three choices before commit", async () => {
    vi.mocked(api.fetchSetupStatus).mockResolvedValue(baseStatus());
    renderDialog("en");

    expect(await screen.findByText(/Your genealogy data and documents stay on this computer/)).toBeInTheDocument();
    expect(screen.getByText(/Library: C:/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Local AI/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Cloud AI/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Skip for now/ })).toBeInTheDocument();
    expect(api.saveSetupChoice).not.toHaveBeenCalled();
  });

  it("renders Spanish labels from the same catalog", async () => {
    vi.mocked(api.fetchSetupStatus).mockResolvedValue(baseStatus());
    renderDialog("es");
    expect(await screen.findByText(/Tus datos genealógicos y documentos se guardan/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /IA local/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /IA en la nube/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Omitir por ahora/ })).toBeInTheDocument();
  });

  it("skip persists the choice, completes setup and closes", async () => {
    vi.mocked(api.fetchSetupStatus).mockResolvedValue(baseStatus());
    vi.mocked(api.saveSetupChoice).mockResolvedValue(
      baseStatus({ setup_choice: "skip", needs_setup: false })
    );
    const { onComplete, onClose } = renderDialog();

    fireEvent.click(await screen.findByRole("button", { name: /Skip for now/ }));
    await waitFor(() => expect(api.saveSetupChoice).toHaveBeenCalledWith("skip"));
    await waitFor(() => expect(onComplete).toHaveBeenCalledWith("skip"));
    expect(onClose).toHaveBeenCalled();
  });

  it("supports keyboard-only navigation from the choices into the cloud form", async () => {
    const user = userEvent.setup();
    vi.mocked(api.fetchSetupStatus).mockResolvedValue(baseStatus());
    renderDialog();

    const local = await screen.findByRole("button", { name: /Local AI/ });
    local.focus();
    await user.tab();
    expect(screen.getByRole("button", { name: /Cloud AI/ })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("heading", { name: "Cloud provider" })).toBeInTheDocument();
    expect(screen.getByLabelText(/Base URL/)).toBeInTheDocument();
  });
});

describe("AiSetupDialog local flow", () => {
  it("shows recommendation, size and licence and requires licence consent before download", async () => {
    vi.mocked(api.fetchSetupStatus)
      .mockResolvedValueOnce(baseStatus())
      .mockResolvedValue(
        baseStatus({
          runtime: runtime({
            state: "downloading",
            download_entry: GEMMA.id,
            bytes_received: 512 * 1024 ** 2,
            total_bytes: GEMMA.total_bytes,
          }),
        })
      );
    vi.mocked(api.startModelDownload).mockResolvedValue({
      started: true,
      runtime: runtime({
        state: "downloading",
        download_entry: GEMMA.id,
        bytes_received: 512 * 1024 ** 2,
        total_bytes: GEMMA.total_bytes,
      }),
    });
    const { onComplete } = renderDialog();
    fireEvent.click(await screen.findByRole("button", { name: /Local AI/ }));

    expect(await screen.findByText("Recommended model: Gemma 3 4B IT")).toBeInTheDocument();
    expect(screen.getByText(/Download size: 2.8 GB/)).toBeInTheDocument();
    expect(screen.getAllByText(/Licence: Gemma Terms of Use/).length).toBeGreaterThan(0);
    expect(screen.getByText(/No usable dedicated GPU/)).toBeInTheDocument();

    const downloadButton = screen.getByRole("button", { name: "Download and use" });
    expect(downloadButton).toBeDisabled();

    const consent = screen.getByRole("checkbox", { name: /I have read the Gemma Terms of Use/ });
    fireEvent.click(consent);
    expect(downloadButton).toBeEnabled();
    fireEvent.click(downloadButton);

    await waitFor(() =>
      expect(api.startModelDownload).toHaveBeenCalledWith("gemma-3-4b-it", true)
    );
    await waitFor(() => expect(onComplete).toHaveBeenCalledWith("local"));
    expect(await screen.findByText(/Downloading Gemma 3 4B IT/)).toBeInTheDocument();
  });

  it("cancels an active download and reports the stopped state", async () => {
    const downloading = baseStatus({
      runtime: runtime({
        state: "downloading",
        download_entry: GEMMA.id,
        bytes_received: 100,
        total_bytes: GEMMA.total_bytes,
      }),
    });
    vi.mocked(api.fetchSetupStatus).mockResolvedValue(downloading);
    vi.mocked(api.cancelModelDownload).mockResolvedValue({
      cancelled: true,
      runtime: runtime({ state: "stopped" }),
    });
    renderDialog();
    fireEvent.click(await screen.findByRole("button", { name: /Local AI/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Cancel download" }));
    await waitFor(() => expect(api.cancelModelDownload).toHaveBeenCalled());
    expect(await screen.findByText("Download cancelled.")).toBeInTheDocument();
  });

  it("reports a failed runtime with its reason and guidance", async () => {
    vi.mocked(api.fetchSetupStatus).mockResolvedValue(
      baseStatus({
        runtime: runtime({
          state: "failed",
          reason: "the model did not fit in available memory",
          guidance: "Choose a smaller model.",
        }),
      })
    );
    renderDialog();
    fireEvent.click(await screen.findByRole("button", { name: /Local AI/ }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("the model did not fit in available memory");
    expect(alert).toHaveTextContent("Choose a smaller model.");
  });

  it("shows a ready model and a VRAM line when hardware is detected", async () => {
    vi.mocked(api.fetchSetupStatus).mockResolvedValue(
      baseStatus({
        runtime: runtime({ state: "ready", model_id: QWEN.id, context: 16384 }),
        hardware: {
          gpus: [],
          ram_bytes: 64 * 1024 ** 3,
          usable_vram_bytes: 24 * 1024 ** 3,
          usable_gpu: {
            name: "NVIDIA GeForce RTX 4090",
            vendor: "nvidia",
            dedicated_vram_bytes: 24 * 1024 ** 3,
            free_vram_bytes: null,
            driver_version: null,
            cuda_major: 13,
            source: "nvidia-smi",
          },
          note: null,
        },
        recommendation: {
          default: QWEN.id,
          alternatives: [],
          cpu_opt_in: null,
          context: 16384,
          cpu_opt_in_context: 4096,
          reason: null,
        },
      })
    );
    renderDialog();
    fireEvent.click(await screen.findByRole("button", { name: /Local AI/ }));
    expect(await screen.findByText(/NVIDIA GeForce RTX 4090/)).toBeInTheDocument();
    expect(screen.getByText(/Model ready: qwen3-vl-30b-a3b-instruct/)).toBeInTheDocument();
  });
});

describe("AiSetupDialog cloud flow", () => {
  it("keeps the key masked, never echoes it and shows the test result", async () => {
    vi.mocked(api.fetchSetupStatus).mockResolvedValue(baseStatus());
    vi.mocked(api.saveCloudSetup).mockResolvedValue({
      saved: true,
      setup_choice: "cloud",
      base_url: "https://api.example.test",
      model: "cloud-1",
      has_key: true,
      available: true,
      reason: null,
      guidance: null,
      models: ["cloud-1"],
    });
    const { onComplete } = renderDialog();
    fireEvent.click(await screen.findByRole("button", { name: /Cloud AI/ }));

    expect(await screen.findByText(/the provider receives content you send/)).toBeInTheDocument();
    const urlInput = screen.getByLabelText(/Base URL/);
    const modelInput = screen.getByLabelText(/^Model$/);
    const keyInput = screen.getByLabelText(/API key/);
    expect(keyInput).toHaveAttribute("type", "password");

    fireEvent.change(urlInput, { target: { value: "https://api.example.test" } });
    fireEvent.change(modelInput, { target: { value: "cloud-1" } });
    fireEvent.change(keyInput, { target: { value: SECRET } });
    fireEvent.click(screen.getByRole("button", { name: "Save and test" }));

    await waitFor(() =>
      expect(api.saveCloudSetup).toHaveBeenCalledWith({
        base_url: "https://api.example.test",
        model: "cloud-1",
        api_key: SECRET,
      })
    );
    await waitFor(() => expect(onComplete).toHaveBeenCalledWith("cloud"));
    expect(
      await screen.findByText(
        /Connection succeeded to https:\/\/api\.example\.test\. Available models: cloud-1/
      )
    ).toBeInTheDocument();
    expect(keyInput).toHaveValue("");
    expect(screen.queryByDisplayValue(SECRET)).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain(SECRET);
  });

  it("shows an unreachable provider with its reason and no key", async () => {
    vi.mocked(api.fetchSetupStatus).mockResolvedValue(baseStatus());
    vi.mocked(api.saveCloudSetup).mockResolvedValue({
      saved: true,
      setup_choice: "cloud",
      base_url: "https://api.example.test",
      model: "cloud-1",
      has_key: true,
      available: false,
      reason: "connection refused",
      guidance: "Check the provider and try again.",
      models: [],
    });
    renderDialog();
    fireEvent.click(await screen.findByRole("button", { name: /Cloud AI/ }));
    fireEvent.change(await screen.findByLabelText(/Base URL/), {
      target: { value: "https://api.example.test" },
    });
    fireEvent.change(screen.getByLabelText(/^Model$/), { target: { value: "cloud-1" } });
    fireEvent.change(screen.getByLabelText(/API key/), { target: { value: SECRET } });
    fireEvent.click(screen.getByRole("button", { name: "Save and test" }));

    expect(await screen.findByText("Provider unreachable")).toBeInTheDocument();
    expect(screen.getByText(/connection refused/)).toBeInTheDocument();
    expect(screen.getByText(/Check the provider and try again/)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain(SECRET);
  });

  it("rejects an empty cloud form without calling the API", async () => {
    vi.mocked(api.fetchSetupStatus).mockResolvedValue(baseStatus());
    renderDialog();
    fireEvent.click(await screen.findByRole("button", { name: /Cloud AI/ }));
    fireEvent.change(await screen.findByLabelText(/^Model$/), { target: { value: "cloud-1" } });
    fireEvent.submit(screen.getByRole("button", { name: "Save and test" }).closest("form")!);
    expect(await screen.findByText(/Fill in the base URL, model and API key/)).toBeInTheDocument();
    expect(api.saveCloudSetup).not.toHaveBeenCalled();
  });
});

describe("formatBytes", () => {
  it("renders GB and MB sizes", () => {
    expect(formatBytes(0)).toBe("0 MB");
    expect(formatBytes(512 * 1024 ** 2)).toBe("512 MB");
    expect(formatBytes(3 * 1024 ** 3)).toBe("3.0 GB");
  });
});
