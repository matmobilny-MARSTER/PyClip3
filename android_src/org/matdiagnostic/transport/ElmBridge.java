package org.matdiagnostic.transport;

import android.Manifest;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.bluetooth.BluetoothSocket;
import android.hardware.usb.UsbManager;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbDeviceConnection;
import android.os.Build;
import androidx.core.content.ContextCompat;
import com.hoho.android.usbserial.driver.UsbSerialDriver;
import com.hoho.android.usbserial.driver.UsbSerialPort;
import com.hoho.android.usbserial.driver.UsbSerialProber;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.UUID;
import java.util.Set;
import java.util.concurrent.Executors;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;

public final class ElmBridge {
    private final Context context;
    private BluetoothSocket socket;
    private UsbSerialPort port;
    private UsbDeviceConnection connection;
    private InputStream input;
    private OutputStream output;
    private static final UUID SPP = UUID.fromString("00001101-0000-1000-8000-00805f9b34fb");
    private static final Set<String> ALLOWED = new java.util.HashSet<>(
        java.util.Arrays.asList("ATI", "STI", "STIX", "STDI", "STMFR", "ATRV", "ATDP", "ATDPN",
            "ATZ", "ATE0", "ATL0", "ATH0", "ATH1", "ATSP0", "03", "07", "0900", "0902", "0904",
            "ATPC", "ATSP5", "ATSP4", "ATIB10", "ATSTFA", "ATSTC8", "ATAT0", "ATFI", "ATSI",
            "020000", "020200", "020400", "020500", "020C00", "020D00", "81", "10C0", "10A0", "17FF00"));
    private static final ScheduledExecutorService CONNECT_TIMER =
        Executors.newSingleThreadScheduledExecutor(r -> {
            Thread thread = new Thread(r, "ELM RFCOMM timeout");
            thread.setDaemon(true);
            return thread;
        });
    private static final long QUERY_INTERVAL_MS = 250;
    private long nextVehicleQuery;

    public ElmBridge(Context context) { this.context = context.getApplicationContext(); }

    private BluetoothAdapter adapter() throws IOException {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
                && context.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT)
                    != PackageManager.PERMISSION_GRANTED) {
            throw new IOException("Zezwól aplikacji na dostęp do urządzeń Bluetooth");
        }
        BluetoothManager manager = (BluetoothManager) context.getSystemService(Context.BLUETOOTH_SERVICE);
        BluetoothAdapter adapter = manager == null ? null : manager.getAdapter();
        if (adapter == null || !adapter.isEnabled()) throw new IOException("Włącz Bluetooth w ustawieniach Androida");
        return adapter;
    }

    private UsbManager usb() throws IOException {
        UsbManager manager = (UsbManager) context.getSystemService(Context.USB_SERVICE);
        if (manager == null) throw new IOException("Telefon nie udostępnia trybu USB host");
        return manager;
    }

    public String[] pairedBluetooth() throws IOException {
        ArrayList<String> result = new ArrayList<>();
        try {
            for (BluetoothDevice device : adapter().getBondedDevices())
                result.add(device.getAddress() + " | " + device.getName());
        } catch (SecurityException e) {
            throw new IOException("Android cofnął dostęp do urządzeń Bluetooth", e);
        }
        return result.toArray(new String[0]);
    }

    public String[] usbDevices() throws IOException {
        ArrayList<String> result = new ArrayList<>();
        for (UsbSerialDriver driver : UsbSerialProber.getDefaultProber().findAllDrivers(usb()))
            result.add(driver.getDevice().getDeviceId() + " | "
                    + driver.getDevice().getVendorId() + ":" + driver.getDevice().getProductId()
                    + " | " + driver.getClass().getSimpleName());
        return result.toArray(new String[0]);
    }

    public synchronized void connectBluetooth(String address) throws IOException {
        close();
        try {
            BluetoothAdapter a = adapter();
            BluetoothDevice device = a.getRemoteDevice(address);
            if (device.getBondState() != BluetoothDevice.BOND_BONDED)
                throw new IOException("Sparuj adapter w ustawieniach Androida");
            BluetoothSocket connecting = device.createRfcommSocketToServiceRecord(SPP);
            socket = connecting;
            ScheduledFuture<?> timeout = CONNECT_TIMER.schedule(() -> {
                try { connecting.close(); } catch (IOException ignored) {}
            }, 12, TimeUnit.SECONDS);
            try {
                connecting.connect();
            } finally {
                timeout.cancel(false);
            }
            input = connecting.getInputStream();
            output = connecting.getOutputStream();
        } catch (SecurityException e) {
            close();
            throw new IOException("Android cofnął dostęp do urządzeń Bluetooth", e);
        } catch (IOException | RuntimeException e) {
            close();
            throw e;
        }
    }

    public synchronized void connectUsb(int id, int baud) throws Exception {
        close();
        UsbManager manager = usb();
        UsbSerialDriver selected = null;
        for (UsbSerialDriver d : UsbSerialProber.getDefaultProber().findAllDrivers(manager))
            if (d.getDevice().getDeviceId() == id) { selected = d; break; }
        if (selected == null || selected.getPorts().size() != 1)
            throw new IOException("Brak obsługiwanego adaptera USB lub niejednoznaczny port");
        if (!manager.hasPermission(selected.getDevice())) requestUsbPermission(manager, selected.getDevice());
        try {
            connection = manager.openDevice(selected.getDevice());
            if (connection == null) throw new IOException("Nie udało się otworzyć portu USB");
            port = selected.getPorts().get(0);
            port.open(connection);
            port.setParameters(baud, 8, UsbSerialPort.STOPBITS_1, UsbSerialPort.PARITY_NONE);
        } catch (IOException | RuntimeException e) { close(); throw e; }
    }

    private void requestUsbPermission(UsbManager manager, UsbDevice selected) throws Exception {
        String action = context.getPackageName() + ".USB_SERIAL_PERMISSION";
        CountDownLatch result = new CountDownLatch(1);
        BroadcastReceiver receiver = new BroadcastReceiver() {
            @Override
            public void onReceive(Context ignored, Intent reply) {
                if (!action.equals(reply.getAction())) return;
                UsbDevice device = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                        ? reply.getParcelableExtra(UsbManager.EXTRA_DEVICE, UsbDevice.class)
                        : reply.getParcelableExtra(UsbManager.EXTRA_DEVICE);
                if (selected.equals(device)) result.countDown();
            }
        };
        ContextCompat.registerReceiver(context, receiver, new IntentFilter(action),
                ContextCompat.RECEIVER_NOT_EXPORTED);
        Intent request = new Intent(action).setPackage(context.getPackageName());
        int flags = PendingIntent.FLAG_CANCEL_CURRENT;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) flags |= PendingIntent.FLAG_MUTABLE;
        PendingIntent permission = PendingIntent.getBroadcast(context, selected.getDeviceId(), request, flags);
        try {
            manager.requestPermission(selected, permission);
            long deadline = android.os.SystemClock.elapsedRealtime() + 30000;
            while (!manager.hasPermission(selected)) {
                if (!selected.equals(manager.getDeviceList().get(selected.getDeviceName())))
                    throw new IOException("Adapter USB odłączono podczas przyznawania dostępu");
                if (result.await(200, TimeUnit.MILLISECONDS) && !manager.hasPermission(selected))
                    throw new IOException("Odmówiono dostępu do adaptera USB");
                if (android.os.SystemClock.elapsedRealtime() >= deadline)
                    throw new IOException("Upłynął czas oczekiwania na dostęp do adaptera USB");
            }
        } finally {
            permission.cancel();
            context.unregisterReceiver(receiver);
        }
    }

    private boolean uchAddress;
    private boolean justReadComfort;

    public synchronized String query(String command) throws Exception {
        if (command == null || (!ALLOWED.contains(command)
                && !command.matches("01[0-9A-F]{2}|21[0-9A-F]{2}|22[0-9A-F]{4}")
                && !command.matches("(ATSH81(7A|01|26|2C|04|51|29)F1|ATIIA(7A|01|26|2C|04|51|29))")))
            throw new IOException("Niedozwolone polecenie diagnostyczne");
        justReadComfort = false;
        if (command.startsWith("ATSH") || "ATPC".equals(command) || "ATZ".equals(command))
            uchAddress = false;
        String reply = exchange(command);
        if ("ATSH8126F1".equals(command) && "OK".equalsIgnoreCase(reply.trim())) uchAddress = true;
        justReadComfort = uchAddress && "21D0".equals(command);
        return reply;
    }

    // Only the two qualified comfort bits. Console queries remain read-only.
    public synchronized String setComfort(String feature, boolean enabled) throws Exception {
        if (!justReadComfort) throw new IOException("Wymagany bieżący odczyt UCH");
        justReadComfort = false;
        final String prefix;
        if ("courtesy_light".equals(feature)) prefix = "3BD00702";
        else if ("extra_wipe".equals(feature)) prefix = "3BD00301";
        else throw new IOException("Nieznana funkcja UCH");
        return exchange(prefix + (enabled ? "01" : "00"));
    }

    private String exchange(String command) throws Exception {
        if (socket == null && port == null) throw new IOException("Brak połączenia z adapterem");
        boolean vehicleQuery = !command.startsWith("AT") && !command.startsWith("ST");
        if (vehicleQuery) {
            long delay = nextVehicleQuery - android.os.SystemClock.elapsedRealtime();
            if (delay > 0) Thread.sleep(delay);
        }
        byte[] request = (command + "\r").getBytes(StandardCharsets.US_ASCII);
        ByteArrayOutputStream response = new ByteArrayOutputStream();
        long deadline = android.os.SystemClock.elapsedRealtime() + 10000;
        byte[] chunk = new byte[256];
        try {
            if (port != null) port.write(request, 1500);
            else { output.write(request); output.flush(); }
            while (android.os.SystemClock.elapsedRealtime() < deadline) {
                int n;
                if (port != null) n = port.read(chunk, 150);
                else {
                    int available = input.available();
                    if (available == 0) { Thread.sleep(15); continue; }
                    n = input.read(chunk, 0, Math.min(chunk.length, available));
                    if (n < 0) throw new IOException("Połączenie z adapterem zostało zamknięte");
                }
                for (int i = 0; i < n; i++) {
                    if (chunk[i] == '>') {
                        for (int j = i + 1; j < n; j++) {
                            if (chunk[j] != '\r' && chunk[j] != '\n' && chunk[j] != ' ')
                                throw new IOException("Nadmiarowe dane za znakiem gotowości ELM");
                        }
                        return response.toString("US-ASCII");
                    }
                    if (response.size() >= 8192) throw new IOException("Odpowiedź adaptera jest za długa");
                    response.write(chunk[i]);
                }
            }
            throw new IOException("Przekroczono czas oczekiwania na odpowiedź ELM327");
        } catch (Exception e) {
            close();
            throw e;
        } finally {
            if (vehicleQuery)
                nextVehicleQuery = android.os.SystemClock.elapsedRealtime() + QUERY_INTERVAL_MS;
        }
    }

    public String readDocument(String uri) throws IOException {
        try (InputStream stream = context.getContentResolver().openInputStream(android.net.Uri.parse(uri))) {
            if (stream == null) throw new IOException("Document unavailable");
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            int n;
            while ((n = stream.read(buffer)) != -1) {
                if (bytes.size() + n > 4 * 1024 * 1024) throw new IOException("Definition exceeds 4 MiB");
                bytes.write(buffer, 0, n);
            }
            return android.util.Base64.encodeToString(bytes.toByteArray(), android.util.Base64.NO_WRAP);
        }
    }

    public void copyDatabase(String uri, String path) throws IOException {
        try (InputStream stream = context.getContentResolver().openInputStream(android.net.Uri.parse(uri));
             FileOutputStream file = new FileOutputStream(path)) {
            if (stream == null) throw new IOException("Nie można otworzyć archiwum DDT");
            byte[] buffer = new byte[65536];
            long total = 0;
            int n;
            while ((n = stream.read(buffer)) != -1) {
                total += n;
                if (total > 2L * 1024 * 1024 * 1024)
                    throw new IOException("Archiwum DDT przekracza 2 GiB");
                file.write(buffer, 0, n);
            }
        }
    }

    public void writeDocument(String uri, String encoded) throws IOException {
        if (encoded == null || encoded.length() > 2 * 1024 * 1024)
            throw new IOException("Raport jest za duży");
        try (OutputStream stream = context.getContentResolver().openOutputStream(
                android.net.Uri.parse(uri), "wt")) {
            if (stream == null) throw new IOException("Nie można otworzyć pliku raportu");
            stream.write(android.util.Base64.decode(encoded, android.util.Base64.NO_WRAP));
        }
    }

    public void exportCommunicationLog(String uri, String path) throws IOException {
        try (InputStream source = new FileInputStream(path);
             OutputStream destination = context.getContentResolver().openOutputStream(
                     android.net.Uri.parse(uri), "wt")) {
            if (destination == null) throw new IOException("Nie można otworzyć pliku logu");
            byte[] buffer = new byte[65536];
            int count;
            while ((count = source.read(buffer)) != -1) destination.write(buffer, 0, count);
        }
    }

    public synchronized void close() {
        try { if (port != null) port.close(); } catch (Exception ignored) {}
        try { if (connection != null) connection.close(); } catch (Exception ignored) {}
        try { if (socket != null) socket.close(); } catch (Exception ignored) {}
        port = null; connection = null; socket = null; input = null; output = null;
    }
}
