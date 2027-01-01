import {closeDatabase, initDatabase} from "./database/connection";
import {runMigrations} from "./database/migrations";
import {seed} from "./database/seed";
import {createCustomer} from "./services/customer.service";
import {createInvoice, deleteInvoice, restoreInvoice} from "./services/invoice.service";
import {resetEnvCache} from "./utils/env";
process.env.ADMIN_USER="admin";
process.env.ADMIN_PASS=crypto.randomUUID();
process.env.JWT_SECRET=crypto.randomUUID();
resetEnvCache();
initDatabase();
try {
  const [, , mode, id] = process.argv;
  if (mode === "init") {
    runMigrations();
    await seed();
    console.log(createCustomer({name:"Sample"}).id);
  } else if (mode === "draft") {
    console.log(createInvoice({customer_id:id, issue_date:"2026-06-01", currency:"USD",
      items:[{description:"Design", quantity:1, unit_price:100, tax_rate:0}]}).id);
  } else if (mode === "delete" || mode === "restore") {
    const action = mode === "delete" ? deleteInvoice : restoreInvoice;
    if (!action(id).success) throw Error(mode);
  } else throw Error("Unknown action");
} finally {
  closeDatabase();
}
