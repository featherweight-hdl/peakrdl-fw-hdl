// A minimal fw_root binding, so an exported register package can be elaborated
// on its own by fw-hdl's front-end parser (plan T-18).
//
// The parser auto-includes `fw_root.sv`, whose `Tbind` parameter is a class
// handle -- without a concrete binding it defaults to `int` and the module does
// not elaborate. A generated register package has no component of its own to
// bind, so this stub supplies an empty one. It says nothing about the register
// map; it exists only to make the compilation unit complete.
`include "fw_hdl_macros.svh"

package fe_root_stub_pkg;
    import fw_hdl_pkg::*;

    class fe_stub_comp extends fw_component;
        function new(string name, fw_component parent = null);
            super.new(name, parent);
        endfunction
    endclass
endpackage

module fe_root_stub;
    import fw_hdl_pkg::*;
    import fe_root_stub_pkg::*;

    logic clock = 1'b0;
    logic reset = 1'b1;

    `fw_root_begin(fe_stub_comp, u_root, clock, reset)
    `fw_root_end
endmodule
