// Adaptador sem interface gráfica para o Assinador TJPR distribuído em launch-advogados.jnlp.
import br.jus.tjpr.assinadordesktop.AssinadorDesktopApp;
import br.jus.tjpr.assinadordesktop.AssinadorHash;
import java.io.DataInputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.PrivateKey;
import java.security.Security;
import java.security.cert.Certificate;
import java.security.cert.X509Certificate;
import java.util.Arrays;
import org.bouncycastle.cms.CMSProcessableByteArray;
import org.bouncycastle.cms.CMSSignedData;
import org.bouncycastle.cms.CMSSignedDataGenerator;
import org.bouncycastle.cms.SignerInformation;
import org.bouncycastle.cms.jcajce.JcaSimpleSignerInfoVerifierBuilder;
import org.bouncycastle.jce.provider.BouncyCastleProvider;

public class AssinarProjudi {
    public static void main(String[] arquivos) throws Exception {
        Security.addProvider(new BouncyCastleProvider());
        AssinadorDesktopApp.setAdvogado(true);
        KeyStore chaves = KeyStore.getInstance("PKCS12");
        PrivateKey chave;
        Certificate[] cadeia;
        try (DataInputStream entrada = new DataInputStream(System.in)) {
            char[] senha = new String(entrada.readNBytes(entrada.readInt()), StandardCharsets.UTF_8).toCharArray();
            try {
                chaves.load(entrada, senha);
                chave = (PrivateKey) chaves.getKey("assinatura", senha);
                cadeia = chaves.getCertificateChain("assinatura");
            } finally {
                Arrays.fill(senha, '\0');
            }
        }
        X509Certificate titular = (X509Certificate) cadeia[0];
        titular.checkValidity();
        AssinadorHash assinador = new AssinadorHash();
        for (int i = 0; i < arquivos.length; i += 2) {
            byte[] pdf = Files.readAllBytes(Path.of(arquivos[i]));
            // A rotina A1 do TJPR assina o resumo SHA-1 e devolve um CMS destacado.
            byte[] resumo = MessageDigest.getInstance("SHA-1").digest(pdf);
            byte[] assinatura = assinador.assinar(resumo, chave, cadeia, titular, Security.getProvider("BC"));
            CMSSignedData destacado = new CMSSignedData(assinatura);
            // O upload externo do Projudi recebe o PDF e a assinatura no mesmo .p7s.
            CMSSignedDataGenerator gerador = new CMSSignedDataGenerator();
            gerador.addSigners(destacado.getSignerInfos());
            gerador.addCertificates(destacado.getCertificates());
            CMSSignedData envelope = gerador.generate(new CMSProcessableByteArray(pdf), true);
            SignerInformation signatario = (SignerInformation) envelope.getSignerInfos().getSigners().iterator().next();
            if (!signatario.verify(new JcaSimpleSignerInfoVerifierBuilder().setProvider("BC").build(titular))) {
                throw new IllegalStateException("Assinatura inválida");
            }
            Files.write(Path.of(arquivos[i + 1]), envelope.getEncoded());
        }
    }
}
