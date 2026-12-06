"""Ties the individual exporters together into one export run."""

import csv
import os

from .exporters import archive, bom, gerbers, ibom, netlist, position


def run_export(board, board_path, options):
    """Run the selected exports. `options` is the dict from LionCircuitsDialog.

    Returns a dict summary:
    {"messages": [...], "warnings": [...], "errors": [...], "files": [...]}.
    """
    out_dir = options["out_dir"]
    messages = []
    warnings = []
    errors = []
    files = []

    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as exc:
        errors.append(f"Can't write to the output folder {out_dir}: {exc.strerror or exc}. "
                      "Pick a different output folder (e.g. one in Documents).")
        return {"messages": messages, "warnings": warnings, "errors": errors, "files": files}

    def name(path):
        """Path relative to the output folder, for the summary dialog
        (which shows the folder once at the top)."""
        return os.path.relpath(path, out_dir)

    bom_path = None
    if options.get("gerbers"):
        try:
            gerber_dir = os.path.join(out_dir, "gerbers")
            # Remove the previous run's files so nothing stale gets zipped.
            gerbers.clean_output_dir(gerber_dir)
            written = gerbers.export_gerbers(board, gerber_dir)
            gerbers.export_drill(board, gerber_dir)
            messages.append(f"Gerbers + drill files: {len(written)} layer(s) -> {name(gerber_dir)}{os.sep}")
            files.append(gerber_dir)

            if options.get("zip"):
                zip_path = os.path.join(out_dir, "gerbers.zip")
                # Inner Cu layers are named INNERn.G<n+1> (.g2, .g3, ...),
                # so a fixed extension list drops them on 4+ layer boards.
                # Include the extension of every layer file we jst wrote.
                extensions = {".gbr", ".gbrjob", ".drl", ".gbl", ".gtl", ".gto",
                              ".gbo", ".gts", ".gbs", ".gko", ".gtp", ".gbp", ".txt"}
                extensions |= {os.path.splitext(p)[1].lower() for p in written}
                archive.zip_directory(gerber_dir, zip_path, extensions=extensions)

                missing = archive.missing_from_zip(zip_path, written)
                if missing:
                    errors.append("Zip is missing layer file(s): " + ", ".join(missing))
                else:
                    messages.append(f"Zipped fab package -> {name(zip_path)}")
                files.append(zip_path)
        except Exception as exc:  # noqa: BLE001 - surface any failure to the dialog
            errors.append(f"Gerbers/drill export failed: {exc}")

    if options.get("bom") or options.get("bom_quote"):
        try:
            missing = bom.missing_mpn_refs(board)
            if missing:
                shown = ", ".join(missing[:15]) + (f" (+{len(missing) - 15} more)" if len(missing) > 15 else "")
                warnings.append(f"{len(missing)} part(s) have no MPN, so they can't be sourced or quoted: {shown}")
        except Exception:
            pass

    if options.get("bom"):
        try:
            bom_path = bom.export_bom(board, out_dir)
            messages.append(f"BOM for assembly -> {name(bom_path)}")
            files.append(bom_path)
        except Exception as exc:
            errors.append(f"BOM for assembly export failed: {exc}")

    if options.get("bom_quote"):
        try:
            project_name = os.path.splitext(os.path.basename(board_path))[0] if board_path else "Untitled"
            quote_path = bom.export_bom_quote(
                board, out_dir,
                project_name=project_name,
                currency=options.get("currency", "INR"),
                number_of_boards=options.get("number_of_boards", 1),
            )
            messages.append(f"BOM for components -> {name(quote_path)}")
            files.append(quote_path)
        except Exception as exc:
            errors.append(f"BOM for components export failed: {exc}")

    if options.get("position"):
        try:
            pos_path = position.export_position(board, out_dir)
            messages.append(f"Position file -> {name(pos_path)}")
            files.append(pos_path)
        except Exception as exc:
            errors.append(f"Position file export failed: {exc}")

    if options.get("ibom"):
        try:
            bom_rows = _read_bom_rows(bom_path) if bom_path else []
            ibom_path, used_real, reason = ibom.export_ibom(board, out_dir, bom_rows, board_path)
            if used_real:
                messages.append(f"Interactive BOM -> {name(ibom_path)}")
            else:
                messages.append(f"Interactive BOM (simple table) -> {name(ibom_path)}")
                warnings.append(f"Interactive board view not generated ({reason}), "
                                "so ibom.html is a simple table.")
            files.append(ibom_path)
        except Exception as exc:
            errors.append(f"Interactive BOM export failed: {exc}")

    if options.get("ipc_netlist"):
        try:
            netlist_path = netlist.export_ipc_netlist(board, out_dir)
            messages.append(f"IPC-D-356 netlist -> {name(netlist_path)}")
            files.append(netlist_path)
        except Exception as exc:
            errors.append(f"IPC-D-356 netlist export failed: {exc}")

    return {"messages": messages, "warnings": warnings, "errors": errors, "files": files}


def _read_bom_rows(bom_path):
    with open(bom_path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))