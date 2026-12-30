#!/usr/bin/perl
# Prepares a Koha for the live test and puts it back. Runs inside the Koha server as the instance user.
# It reads one command a line from its input, as a JSON list, and answers each with one line of JSON:
#   ["version"]             of Koha
#   ["counts"]              the number of rows in every table
#   ["setup"]               creates its own library, patrons, keys, record and items; answers with their ids and keys
#   ["pref", NAME, VALUE]   changes one of the REST settings
#   ["teardown"]            removes what setup created and restores the settings
# When the input ends without a teardown (the test was stopped), it does the teardown by itself.
# Everything it creates is marked KAC; it never touches a row it did not create.
use Modern::Perl;
use JSON qw( encode_json decode_json );
use C4::Context;
use C4::Biblio qw( AddBiblio DelBiblio );
use MARC::Record;
use MARC::Field;
use Koha;
use Koha::ApiKey;
use Koha::ApiKeys;
use Koha::Biblios;
use Koha::Checkouts;
use Koha::Holds;
use Koha::Item;
use Koha::ItemTypes;
use Koha::Libraries;
use Koha::Library;
use Koha::Patron;
use Koha::Patron::Categories;
use Koha::Patrons;

my @PREFS = qw( RESTOAuth2ClientCredentials RESTBasicAuth RESTPublicAPI RESTPublicAnonymousRequests RESTdefaultPageSize );
C4::Context->interface('commandline');
my $state;    # what setup created, until teardown has removed it

sub run {
    my ( $action, @args ) = @_;
if ( $action eq 'pref' ) {
    die "not a REST setting\n" unless grep { $_ eq $args[0] } @PREFS;
    C4::Context->set_preference(@args);
} elsif ( $action eq 'setup' ) {
    die "a library KAC1 exists already: run teardown first\n" if Koha::Libraries->find('KAC1');
    $state = { prefs => { map { $_ => C4::Context->preference($_) } @PREFS } };
    C4::Context->set_preference( 'RESTOAuth2ClientCredentials', 1 );
    C4::Context->set_preference( 'RESTBasicAuth',               1 );
    Koha::Library->new( { branchcode => 'KAC1', branchname => 'Client Test Library' } )->store;
    my $category = Koha::Patron::Categories->search( { category_type => 'A' } )->next->categorycode;
    my $n        = 0;

    # flags: catalogue (4) + borrowers (16) + reserveforothers (64) + circulate (2) + updatecharges (1024); the second has none.
    for my $p ( [ staff => 'Api', 1110 ], [ noperm => 'Nopermission', 0 ], [ reader => 'Khan', 0 ], [ reader2 => 'Khan', 0 ] ) {
        my ( $key, $surname, $flags ) = @$p;
        $n++;
        my $patron = Koha::Patron->new(
            {
                surname      => "KAC $surname", firstname => "Test $n", cardnumber => "KACCARD$n", userid => "kacuser$n",
                categorycode => $category, branchcode => 'KAC1', flags => $flags, dateexpiry => '2099-12-31',
            }
        )->store;
        $state->{patrons}{$key} = $patron->borrowernumber + 0;
        next if $key =~ /^reader/;
        $patron->set_password( { password => 'Kac-test-Pass1', skip_validation => 1 } );
        my $api = Koha::ApiKey->new( { patron_id => $patron->borrowernumber, description => 'KAC live test' } )->store;
        $state->{keys}{$key} = { client_id => $api->client_id, client_secret => $api->plain_text_secret };
    }
    my $record = MARC::Record->new;
    $record->leader('00000nam a2200000 a 4500');
    $record->append_fields( MARC::Field->new( '245', '1', '0', a => 'KAC test book' ) );
    ( $state->{biblio_id}, my $bi ) = AddBiblio( $record, '' );
    my $itype = Koha::ItemTypes->search( { notforloan => 0 }, { order_by => 'itemtype' } )->search( { itemtype => { -in => [ 'BK', 'CF', 'CR' ] } } )->next->itemtype;
    for my $i ( 1 .. 3 ) {
        push @{ $state->{items} }, Koha::Item->new(
            {
                biblionumber => $state->{biblio_id}, biblioitemnumber => $bi, barcode => "KACITEM$i",
                homebranch   => 'KAC1',            holdingbranch    => 'KAC1', itype => $itype,
            }
        )->store->itemnumber + 0;
    }
    return $state;
} elsif ( $action eq 'teardown' ) {
    return 'nothing to restore' unless $state;
    my @patrons = map { $_->borrowernumber } Koha::Patrons->search( { cardnumber => { -like => 'KACCARD%' }, branchcode => 'KAC1' } )->as_list;
    Koha::Holds->search( { borrowernumber => \@patrons } )->delete     if @patrons;
    if (@patrons) {
        my $loans = Koha::Checkouts->search( { borrowernumber => \@patrons } );
        C4::Context->dbh->do( 'DELETE FROM checkout_renewals WHERE checkout_id = ?', undef, $_ ) for $loans->get_column('issue_id');
        $loans->delete;
    }
    C4::Context->dbh->do( 'DELETE FROM oauth_access_tokens WHERE client_id = ?', undef, $_->{client_id} ) for values %{ $state->{keys} };
    Koha::ApiKeys->search( { patron_id => \@patrons } )->delete        if @patrons;
    if ( my $biblio = $state->{biblio_id} && Koha::Biblios->find( $state->{biblio_id} ) ) {
        $_->delete for $biblio->items->as_list;
        DelBiblio( $biblio->biblionumber );
    }
    my $dbh = C4::Context->dbh;
    for my $id (@patrons) {
        $dbh->do( "DELETE FROM $_ WHERE borrowernumber = ?", undef, $id ) for qw( old_reserves old_issues statistics );
        Koha::Patrons->find($id)->delete;
        $dbh->do( 'DELETE FROM deletedborrowers WHERE borrowernumber = ?', undef, $id );
    }
    if ( my $biblio = $state->{biblio_id} ) {
        $dbh->do( "DELETE FROM $_ WHERE biblionumber = ?", undef, $biblio ) for qw( deleteditems deletedbiblioitems deletedbiblio );
    }
    if ( my $library = Koha::Libraries->find('KAC1') ) { $library->delete }
    C4::Context->set_preference( $_, $state->{prefs}{$_} ) for keys %{ $state->{prefs} || {} };
    undef $state;
    return 'restored';
} elsif ( $action eq 'version' ) {
    return join '.', ( split /[.]/, Koha::version() )[ 0 .. 2 ];
} elsif ( $action eq 'counts' ) {
    my $dbh = C4::Context->dbh;
    my %count = map { $_ => $dbh->selectrow_array("SELECT COUNT(*) FROM `$_`") + 0 } @{ $dbh->selectcol_arrayref('SHOW TABLES') };
    return \%count;
} else {
    die "unknown command
";
}
    return 'done';
}

$| = 1;
$SIG{$_} = 'IGNORE' for qw( INT TERM HUP PIPE );
while ( my $line = <STDIN> ) {
    my $answer = eval { { ok => run( @{ decode_json($line) } ) } } || { error => "$@" };
    say encode_json($answer);
}
run('teardown') if $state;
