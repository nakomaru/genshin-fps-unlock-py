// Creates and names functions at given RVAs of a flat memory image, and writes their decompiled C.
//
// Arguments: <output file> <targets file> <hex RVA of the frame rate limit, or 0>
// Each line of the targets file is "<hex RVA> <function name>". Run through tools/decompile.py.

import java.io.File;
import java.io.PrintWriter;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.List;

import ghidra.app.cmd.disassemble.DisassembleCommand;
import ghidra.app.cmd.function.CreateFunctionCmd;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.data.IntegerDataType;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.SourceType;

public class DecompileFlat extends GhidraScript {
    private static final int TIMEOUT_SECONDS = 60;

    @Override
    protected void run() throws Exception {
        String[] args = getScriptArgs();
        Address base = currentProgram.getMinAddress();
        long limit = Long.parseLong(args[2], 16);
        if (limit != 0) {
            createData(base.add(limit), IntegerDataType.dataType);
            createLabel(base.add(limit), "FRAME_RATE_LIMIT", true);
        }
        List<String> targets = Files.readAllLines(Paths.get(args[1]));
        for (String target : targets) {
            String[] parts = target.split(" ");
            Address entry = base.add(Long.parseLong(parts[0], 16));
            new DisassembleCommand(entry, null, true).applyTo(currentProgram, monitor);
            new CreateFunctionCmd(entry).applyTo(currentProgram, monitor);
            Function function = getFunctionAt(entry);
            if (function != null) {
                function.setName(parts[1], SourceType.USER_DEFINED);
            }
        }
        DecompInterface decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);
        try (PrintWriter out = new PrintWriter(new File(args[0]), "UTF-8")) {
            for (String target : targets) {
                String[] parts = target.split(" ");
                Function function = getFunctionAt(base.add(Long.parseLong(parts[0], 16)));
                out.print("// " + parts[1] + " at RVA 0x" + parts[0] + "\n");
                if (function == null) {
                    out.print("// Ghidra made no function here.\n\n");
                    continue;
                }
                DecompileResults result = decompiler.decompileFunction(function, TIMEOUT_SECONDS, monitor);
                String c = result.decompileCompleted() ? result.getDecompiledFunction().getC()
                        : "// " + result.getErrorMessage() + "\n";
                out.print(c.replace("\r\n", "\n") + "\n");
            }
        } finally {
            decompiler.dispose();
        }
    }
}
